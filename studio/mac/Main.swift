import AppKit
import WebKit
import UniformTypeIdentifiers

// The native window owns only the loopback session it starts.
final class Window: NSObject, NSApplicationDelegate, NSWindowDelegate,
                    WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate, WKScriptMessageHandler {
    private var window: NSWindow!
    private var web: WKWebView?
    private var child: Process?
    private var control: Pipe?
    private var origin: URL?
    private var graphURL: URL?
    private var workspaceURL: URL?
    private var showInbox = false
    private var savedDigest: String?
    private var closing = false
    private var nextSession: (() -> Void)?
    private var guarded = false
    private var generation = UUID()
    private var loading = false
    private var checkingSave = false
    private var saveCheckID = UUID()
    private var dispatchTicket: UUID?
    private var confirmedSnapshot: String?
    private var detached = false
    private var quitApproved = false
    private var startupFailed = false
    private var shutdownNotice: DispatchWorkItem?

    func applicationDidFinishLaunching(_ notification: Notification) {
        #if SMOKE
        NSApp.setActivationPolicy(.accessory)
        #else
        NSApp.setActivationPolicy(.regular)
        #endif
        makeMenu()
        let frame = NSRect(x: 0, y: 0, width: 1340, height: 830)
        window = NSWindow(contentRect: frame, styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.title = "Clauck Studio"
        window.minSize = NSSize(width: 830, height: 560)
        window.center()
        window.delegate = self
        #if SMOKE
        DispatchQueue.main.asyncAfter(deadline: .now()+30) { self.finishSmoke(false) }
        #else
        if let screen = window.screen, window.frame.height > screen.visibleFrame.height {
            window.setFrame(screen.visibleFrame.insetBy(dx: 12, dy: 12), display: false)
        }
        window.setFrameAutosaveName("Studio")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        configureUpdates()
        #endif
        do {
            if let file = try pathOption("--open") { graphURL = URL(fileURLWithPath: file) }
            if let pin = try pathOption("--snapshot") {
                guard graphURL == nil, pin.utf8.count == 64,
                      pin.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil
                    else { throw LaunchError.invalidPath }
                savedDigest = pin
            }
            if let space = try pathOption("--home") {
                guard space.hasPrefix("/") else { throw LaunchError.invalidPath }
                workspaceURL = URL(fileURLWithPath: space)
            }
        } catch {
            loading = false
            _ = ask("Invalid launch options", "Use one graph file and one full path to a private workspace.")
            NSApp.terminate(nil)
            return
        }
        showInbox = CommandLine.arguments.contains("--inbox")
        start()
    }

    private enum LaunchError: Error { case invalidPath }
    private func pathOption(_ name: String) throws -> String? {
        let argv = CommandLine.arguments
        var value: String?
        for (i, arg) in argv.enumerated() where arg == name || arg.hasPrefix(name+"=") {
            guard value == nil else { throw LaunchError.invalidPath }
            if arg == name {
                guard i+1 < argv.count, !argv[i+1].hasPrefix("--") else { throw LaunchError.invalidPath }
                value = argv[i+1]
            } else {
                value = String(arg.dropFirst(name.count + 1))
            }
            guard value?.isEmpty == false else { throw LaunchError.invalidPath }
        }
        return value
    }

    #if !SMOKE
    private struct LocalBuild: Decodable {
        let version: String
        let build: Int
        let sha256: String
        let notes: String
    }
    private struct ChannelState: Decodable {
        let current: LocalBuild
        let update: LocalBuild?
        let previous: LocalBuild?
    }
    private let updateButton = NSButton()
    private var updateCheckRunning = false
    private var applyingBuild = false
    private var readinessAttempt: UUID?
    private var otherSession: Bool {
        NSWorkspace.shared.runningApplications.contains {
            $0.processIdentifier != ProcessInfo.processInfo.processIdentifier &&
            $0.bundleURL?.standardizedFileURL == Bundle.main.bundleURL.standardizedFileURL
        }
    }
    private var updateTimer: Timer?
    private var installed: Bool { Bundle.main.bundleURL.path == "/Applications/Clauck Studio.app" }
    private var version: String { Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "" }
    private var buildNumber: String { Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "" }

    private func configureUpdates() {
        guard installed else { return }
        let accessory = NSTitlebarAccessoryViewController()
        let bar = NSView(frame: NSRect(x: 0, y: 0, width: 195, height: 24))
        updateButton.bezelStyle = .rounded
        updateButton.controlSize = .small
        updateButton.target = self
        updateButton.action = #selector(checkForUpdates)
        updateButton.title = "v" + version + " · Check for Updates"
        updateButton.frame = bar.bounds.insetBy(dx: 3, dy: 1)
        bar.addSubview(updateButton)
        accessory.view = bar
        accessory.layoutAttribute = .right
        window.addTitlebarAccessoryViewController(accessory)
        updateTimer = Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { [weak self] _ in
            self?.readChannel(interactive: false)
        }
    }

    private func localTool(_ arguments: [String], complete: @escaping (Data?) -> Void) {
        guard let resource = Bundle.main.resourceURL else { complete(nil); return }
        let p = Process(), pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = ["-I", "-B", resource.appendingPathComponent("studio/update_mac.py").path] + arguments
        p.environment = ["HOME": FileManager.default.homeDirectoryForCurrentUser.path, "PATH": "/usr/bin:/bin"]
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = pipe
        p.standardError = FileHandle.nullDevice
        DispatchQueue.global(qos: .userInitiated).async {
            do {
                try p.run()
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                let success = p.terminationReason == .exit && p.terminationStatus == 0
                DispatchQueue.main.async { complete(success ? data : nil) }
            } catch { DispatchQueue.main.async { complete(nil) } }
        }
    }

    @objc private func checkForUpdates() { readChannel(interactive: true) }
    @objc private func rollBack() { readChannel(interactive: true, rollback: true) }
    private func readChannel(interactive: Bool, rollback: Bool = false) {
        guard installed, !applyingBuild, !closing, !updateCheckRunning else { return }
        updateCheckRunning = true
        localTool(["check"]) { [weak self] data in
            guard let self = self else { return }
            self.updateCheckRunning = false
            guard !self.closing, !self.applyingBuild else { return }
            guard let data = data, let state = try? JSONDecoder().decode(ChannelState.self, from: data),
                  state.current.version == self.version, String(state.current.build) == self.buildNumber else {
                self.updateButton.title = "Check Local Updates"
                if interactive {
                    _ = self.ask("Can’t verify this installation", "Reopen Studio from Applications. Check the private local update folder if this continues. No update was installed.")
                }
                return
            }
            if let new = state.update {
                self.updateButton.title = "Update to " + new.version + "  ↑"
                self.updateButton.toolTip = new.notes
                self.updateButton.contentTintColor = .controlAccentColor
            } else {
                self.updateButton.title = "v" + self.version + " · Check for Updates"
                self.updateButton.toolTip = "Only checks builds prepared on this Mac."
                self.updateButton.contentTintColor = nil
            }
            guard interactive else { return }
            guard let target = rollback ? state.previous : state.update else {
                _ = self.ask(rollback ? "No previous build" : "You’re up to date",
                    "Clauck Studio " + self.version + " (build " + self.buildNumber + "). Only builds staged on this Mac are available.")
                return
            }
            guard !self.checkingSave, !self.loading, self.dispatchTicket == nil, let view = self.web else {
                _ = self.ask("Studio is busy", "Wait until the current operation finishes and try again.")
                return
            }
            guard !self.otherSession else {
                _ = self.ask("Another copy is open", "Close the other window of the installed app before updating.")
                return
            }
            let title = (rollback ? "Restore " : "Install ") + "Clauck Studio " + target.version + "?"
            let message = target.notes + "\n\nBuild " + String(target.build) + " · prepared locally. Studio will verify the app and restart with your saved provider settings. Your workspace stays in place. Changing versions does not restore old data.\n\nSHA-256 " + target.sha256
            guard self.ask(title, message, rollback ? "Restore and Restart" : "Install and Restart"),
                  self.web === view, !self.closing else { return }
            self.applyingBuild = true
            let attempt = UUID()
            self.readinessAttempt = attempt
            self.updateButton.isEnabled = false
            let timeout = DispatchWorkItem { [weak self] in
                guard let self = self, self.readinessAttempt == attempt else { return }
                self.cancelUpdate("Could not verify editor readiness. Reopen the app if necessary.")
            }
            DispatchQueue.main.asyncAfter(deadline: .now()+10, execute: timeout)
            view.callAsyncJavaScript("document.activeElement?.blur(); document.body.inert=true; return await window.studioUpdateReadiness()", arguments: [:], in: nil, in: .page) { [weak self] result in
                guard let self = self, self.readinessAttempt == attempt else { return }
                timeout.cancel()
                guard case .success(let response) = result, let reason = response as? String,
                      self.web === view, !self.closing, self.dispatchTicket == nil, !self.checkingSave else {
                    self.cancelUpdate("Could not verify editor readiness. Try again after saving.")
                    return
                }
                guard reason.hasPrefix("ready:") else { self.cancelUpdate(reason); return }
                guard reason == "ready:" + (self.confirmedSnapshot ?? ""), !self.otherSession else {
                    self.cancelUpdate("Another view or save appeared. Check the graph before updating.")
                    return
                }
                self.readinessAttempt = nil
                self.savedDigest = self.confirmedSnapshot
                self.nextSession = { [weak self] in
                    self?.exchangeBuild(target, current: state.current, rollback: rollback)
                }
                self.stop()
            }
        }
    }

    private func cancelUpdate(_ reason: String) {
        readinessAttempt = nil
        web?.evaluateJavaScript("document.body.inert=false")
        updateButton.isEnabled = true
        applyingBuild = false
        _ = ask("Update paused", reason)
    }

    private func exchangeBuild(_ build: LocalBuild, current: LocalBuild, rollback: Bool) {
        guard !otherSession else {
            cancelUpdate("Another installed window opened. Close it before trying again.")
            start()
            return
        }
        window.title = "Clauck Studio — verifying the local build"
        localTool([rollback ? "rollback" : "update", "--running", current.sha256, "--expected", build.sha256]) { [weak self] data in
            guard let self = self else { return }
            guard let data = data, let installed = try? JSONDecoder().decode(LocalBuild.self, from: data),
                  installed.sha256 == build.sha256, installed.version == build.version,
                  installed.build == build.build else {
                self.cancelUpdate("Installation could not be confirmed. Reopen Studio from Applications. Check the build number before trying again.")
                NSApp.terminate(nil)
                return
            }
            self.updateTimer?.invalidate()
            let configuration = NSWorkspace.OpenConfiguration()
            configuration.createsNewApplicationInstance = true
            var arguments: [String] = []
            if let url = self.workspaceURL { arguments += ["--home", url.path] }
            if let pin = self.savedDigest { arguments += ["--snapshot", pin] }
            else if let url = self.graphURL { arguments += ["--open", url.path] }
            if self.showInbox { arguments.append("--inbox") }
            configuration.arguments = arguments
            NSWorkspace.shared.openApplication(at: Bundle.main.bundleURL, configuration: configuration) { app, error in
                DispatchQueue.main.async {
                    if app == nil || error != nil {
                        _ = self.ask("Update installed", "Open Clauck Studio from Applications to continue.")
                    }
                    self.applyingBuild = false
                    NSApp.terminate(nil)
                }
            }
        }
    }
    #endif


    private func makeMenu() {
        let main = NSMenu()
        func group(_ name: String) -> NSMenu {
            let m = NSMenu(title: name)
            let item = NSMenuItem()
            main.addItem(item)
            item.submenu = m
            return m
        }
        func add(_ menu: NSMenu, _ name: String, _ key: String, _ action: Selector, to target: AnyObject? = nil) {
            let item = menu.addItem(withTitle: name, action: action, keyEquivalent: key)
            item.target = target
        }
        let app = group("Clauck Studio")
        add(app,"About Clauck Studio","",#selector(NSApplication.orderFrontStandardAboutPanel(_:)))
        add(app,"Settings…",",",#selector(settings), to: self)
        #if !SMOKE
        if installed {
            add(app,"Check for Updates…","",#selector(checkForUpdates), to: self)
            add(app,"Restore Previous Build…","",#selector(rollBack), to: self)
        }
        #endif
        app.addItem(.separator())
        add(app,"Hide Clauck Studio","h",#selector(NSApplication.hide(_:)))
        add(app,"Quit Clauck Studio","q",#selector(NSApplication.terminate(_:)))
        let file = group("File")
        add(file,"Open Graph…","o",#selector(openGraph), to: self)
        add(file,"Open Evidence ZIP…","",#selector(openEvidence), to: self)
        add(file,"Save Graph","s",#selector(saveGraph), to: self)
        add(file,"Save As…","s",#selector(saveAs), to: self)
        file.items.last?.keyEquivalentModifierMask = [.command, .shift]
        file.addItem(.separator())
        add(file,"Start Guarded Session…","",#selector(useTrial), to: self)
        add(file,"Reopen with Saved Settings…","",#selector(standard), to: self)
        file.addItem(.separator())
        add(file,"Close","w",#selector(NSWindow.performClose(_:)))
        let edit = group("Edit")
        add(edit,"Undo","z",#selector(undoGraph), to: self)
        add(edit,"Redo","Z",#selector(redoGraph), to: self)
        edit.addItem(.separator())
        for (name,key,selector) in [("Cut","x","cut:"),("Copy","c","copy:"),("Paste","v","paste:"),("Select All","a","selectAll:")] {
            add(edit,name,key,NSSelectorFromString(selector))
        }
        let view = group("View")
        add(view,"Decision Inbox","i",#selector(inbox), to: self)
        add(view,"Fit Graph","0",#selector(fitGraph), to: self)
        add(view,"Enter Full Screen","",#selector(NSWindow.toggleFullScreen(_:)))
        NSApp.mainMenu = main
    }

    @objc private func saveAs() {
        #if !SMOKE
        if applyingBuild { return }
        #endif
        guard !closing, !checkingSave, !loading else { return }
        web?.evaluateJavaScript("document.activeElement?.blur();if(!document.querySelector('dialog[open]'))document.getElementById('saveAs').click()")
    }
    @objc private func settings() {
        #if !SMOKE
        if applyingBuild { return }
        #endif
        guard !closing, !checkingSave, !loading else { return }
        web?.evaluateJavaScript("if(!document.querySelector('dialog[open]'))document.getElementById('providerSettings').click()")
    }
    @objc private func saveGraph() {
        #if !SMOKE
        if applyingBuild { return }
        #endif
        guard let view = web, !closing, !checkingSave, !loading else { return }
        guard dispatchTicket == nil else { return }
        let ticket = UUID()
        dispatchTicket = ticket
        DispatchQueue.main.asyncAfter(deadline: .now()+5) { [weak self] in
            guard let self = self, self.dispatchTicket == ticket else { return }
            self.dispatchTicket = nil
            _ = self.ask("Save could not be confirmed", "The editor did not respond. If you close it, check the local graphs before resuming.")
        }
        view.evaluateJavaScript("document.activeElement?.blur();if(!document.querySelector('dialog[open]'))document.getElementById('save').click()") { [weak self] _, error in
            guard let self = self, self.web === view, self.dispatchTicket == ticket else { return }
            self.dispatchTicket = nil
            if error != nil { _ = self.ask("Save could not be confirmed", "Check the graph and try saving again before closing.") }
        }
    }
    @objc private func undoGraph() {
        #if !SMOKE
        if applyingBuild { return }
        #endif
        web?.evaluateJavaScript("if(document.activeElement.matches('input,textarea'))document.execCommand('undo');else if(!document.querySelector('dialog[open]'))document.getElementById('undo').click()")
    }
    @objc private func redoGraph() {
        #if !SMOKE
        if applyingBuild { return }
        #endif
        web?.evaluateJavaScript("if(document.activeElement.matches('input,textarea'))document.execCommand('redo');else if(!document.querySelector('dialog[open]'))document.getElementById('redo').click()")
    }
    @objc private func openEvidence() {
        #if !SMOKE
        if applyingBuild { return }
        #endif
        guard !closing, !loading, !checkingSave else { return }
        web?.evaluateJavaScript("if(!document.querySelector('dialog[open]'))ArchiveReader.open()")
    }
    @objc private func inbox() {
        #if !SMOKE
        if applyingBuild { return }
        #endif
        web?.evaluateJavaScript("if(!document.querySelector('dialog[open]'))document.getElementById('inbox').click()")
    }
    @objc private func fitGraph() { web?.evaluateJavaScript("document.getElementById('fit').click()") }

    private func ask(_ title: String, _ text: String, _ proceed: String? = nil) -> Bool {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = text
        alert.addButton(withTitle: proceed == nil ? "OK" : "Cancel")
        if let proceed = proceed { alert.addButton(withTitle: proceed) }
        return alert.runModal() == .alertSecondButtonReturn
    }
    private func afterSaveCheck(_ proceed: @escaping (String?) -> Void) {
        guard !closing, !checkingSave, nextSession == nil else { return }
        guard let view = web else { proceed(nil); return }
        guard dispatchTicket == nil else {
            _ = ask("Save in progress", "Keep this session open until saving finishes, then try again.")
            return
        }
        let unconfirmed: (String) -> Void = { [weak self, weak view] message in
            guard let self = self, let view = view, self.web === view else { return }
            if self.ask("Save is unconfirmed", message + " You may lose unsaved edits. Check Graphs before resuming.", "Continue Without Saving"),
               self.web === view, !self.closing {
                proceed(self.confirmedSnapshot)
            }
        }
        checkingSave = true
        let ticket = UUID()
        saveCheckID = ticket
        let id = generation
        let timeout = DispatchWorkItem { [weak self] in
            guard let self = self, self.generation == id, self.saveCheckID == ticket, self.checkingSave else { return }
            self.checkingSave = false
            unconfirmed("The editor did not respond in time.")
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 5, execute: timeout)
        view.evaluateJavaScript("(() => { if (typeof window.studioSavePending !== 'boolean') return 'unknown'; if (window.studioSavePending) return 'pending'; if (window.studioSaveFailed) return 'failed'; return 'ready:' + (document.body.dataset.savedDigest || ''); })()") { [weak self] value, error in
            guard let self = self, !timeout.isCancelled, self.saveCheckID == ticket, self.checkingSave, self.generation == id, self.web === view else { return }
            timeout.cancel()
            self.checkingSave = false
            guard error == nil, let status = value as? String, status.hasPrefix("ready:") else {
                if value as? String == "pending" {
                    unconfirmed("A save is still in progress. Cancel to wait for confirmation.")
                } else if value as? String == "failed" {
                    unconfirmed("The last save failed. Cancel to fix the graph or retry.")
                } else {
                    unconfirmed("The editor could not verify its save status.")
                }
                return
            }
            let pin = String(status.dropFirst(6))
            proceed(pin.range(of: "^[0-9a-f]{64}$", options: .regularExpression) == nil ? nil : pin)
        }
    }
    private func confirmRestart() -> Bool {
        #if !SMOKE
        if applyingBuild { return false }
        #endif
        return !closing && !checkingSave && !loading && (web == nil || ask("Start a new local session?",
            "Save changes first. Unsaved edits will close. Active runs will pause after work already in progress.", "Continue"))
    }
    @objc private func openGraph() {
        #if !SMOKE
        if applyingBuild { return }
        #endif
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        guard panel.runModal() == .OK, let url = panel.url, confirmRestart() else { return }
        afterSaveCheck { [weak self] _ in
            guard let self = self else { return }
            self.graphURL = url
            self.savedDigest = nil
            self.guarded = false
            self.replaceSession()
        }
    }
    @objc private func useTrial() { switchMode(true) }
    @objc private func standard() { switchMode(false) }

    private func switchMode(_ trial: Bool) {
        #if !SMOKE
        if applyingBuild { return }
        #endif
        guard !loading, !closing, !checkingSave else { return }
        guard web != nil else { guarded = trial; replaceSession(); return }
        guard ask("Start a new local session?", "Studio will reopen the saved graph if available, otherwise the original file or starter graph. Unsaved changes will close. Active work will pause at its next checkpoint.", "Continue") else { return }
        afterSaveCheck { [weak self] pin in
            guard let self = self else { return }
            self.savedDigest = pin
            self.guarded = trial
            self.replaceSession()
        }
    }

    private func replaceSession() {
        if child != nil {
            nextSession = { [weak self] in self?.start() }
            stop()
        } else { stop(); start() }
    }

    private func stop() {
        origin = nil
        web?.stopLoading()
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "studioSnapshot")
        web?.navigationDelegate = nil
        web?.uiDelegate = nil
        window.contentView = nil
        web = nil
        checkingSave = false
        dispatchTicket = nil
        window.title = "Clauck Studio — saving checkpoints"
        loading = true
        try? control?.fileHandleForWriting.close()
        control = nil
        shutdownNotice?.cancel()
        guard let process = child else { return }
        let status = NSTextField(labelWithString: "Waiting for active work and checkpoints to finish…")
        status.alignment = .center
        status.frame = NSRect(x: 0, y: 0, width: 830, height: 560)
        window.contentView = status
        let notice = DispatchWorkItem { [weak self, weak process] in
            guard let self = self, let process = process, self.child === process, self.control == nil else { return }
            self.window.title = "Clauck Studio — still waiting for active work"
            status.stringValue = "Active work is taking longer than expected. Waiting for it to finish safely."
            #if !SMOKE
            self.offerBackgroundExit(process)
            #endif
        }
        shutdownNotice = notice
        DispatchQueue.main.asyncAfter(deadline: .now() + 15, execute: notice)
    }

    #if !SMOKE
    private func offerBackgroundExit(_ process: Process) {
        guard child === process, control == nil, process.isRunning else { return }
        let alert = NSAlert()
        alert.messageText = "Still finishing local work"
        alert.informativeText = "You can wait here or close Studio and leave the local process to finish. If you leave, checkpoint completion is unconfirmed. Check the journal before retrying."
        alert.addButton(withTitle: "Keep Waiting")
        alert.addButton(withTitle: "Close and Leave Running")
        let answer = alert.runModal()
        guard child === process, control == nil, process.isRunning else { return }
        if answer == .alertSecondButtonReturn {
            applyingBuild = false
            nextSession = nil
            detached = true
            process.terminationHandler = nil
            if closing { NSApp.reply(toApplicationShouldTerminate: true) }
            else { NSApp.terminate(nil) }
        } else {
            DispatchQueue.main.asyncAfter(deadline: .now()+30) { [weak self, weak process] in
                if let process = process { self?.offerBackgroundExit(process) }
            }
        }
    }
    #endif

    private func start() {
        guard child == nil else { return }
        guard let resource = Bundle.main.resourceURL else { loading = false; failed(); return }
        startupFailed = false
        loading = true
        window.title = "Clauck Studio — starting"
        let pipe = Pipe(), output = Pipe(), p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        var args = ["-B","-E","-s", resource.appendingPathComponent("studio/app.py").path,"--no-open","--watch-stdin"]
        if guarded { args.append("--native-trial") }
        if let pin = savedDigest { args += ["--snapshot",pin] }
        else if let url = graphURL { args += ["--open",url.path] }
        #if SMOKE
        guard let home = ProcessInfo.processInfo.environment["CLAUCK_TEST_HOME"] else { exit(2) }
        args += ["--home",home]
        #else
        if let workspace = workspaceURL { args += ["--home",workspace.path] }
        #endif
        if showInbox { args.append("--inbox") }
        p.arguments = args
        let inherited = ProcessInfo.processInfo.environment
        var environment = ["HOME": FileManager.default.homeDirectoryForCurrentUser.path,
                           "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]
        for key in ["TMPDIR", "LANG", "LC_ALL", "LC_CTYPE"] {
            if let value = inherited[key], !value.isEmpty { environment[key] = value }
        }
        p.environment = environment
        p.currentDirectoryURL = resource
        p.standardInput = pipe
        p.standardOutput = output
        p.standardError = FileHandle.nullDevice
        let id = UUID()
        generation = id
        child = p
        control = pipe
        p.terminationHandler = { [weak self] process in
            DispatchQueue.main.async {
                guard let self = self, self.generation == id else { return }
                self.shutdownNotice?.cancel()
                self.shutdownNotice = nil
                self.child = nil
                self.loading = false
                self.control = nil
                self.checkingSave = false
                if self.closing || self.nextSession != nil {
                    #if !SMOKE
                    if process.terminationReason != .exit || process.terminationStatus != 0 {
                        if self.applyingBuild {
                            self.nextSession = nil
                            self.cancelUpdate("Could not verify the last checkpoint. The installation has not changed.")
                            self.start()
                            return
                        }
                        _ = self.ask("Local session ended unexpectedly", "Checkpoint completion could not be verified. Inspect the journal before resuming work.")
                    }
                    #endif
                }
                if self.closing { NSApp.reply(toApplicationShouldTerminate: true); return }
                if let next = self.nextSession { self.nextSession = nil; next(); return }
                if self.startupFailed { return }
                if self.guarded && process.terminationStatus == 0 && self.web == nil {
                    self.guarded = false
                    self.start()
                } else { self.failed() }
            }
        }
        do { try p.run() } catch {
            child = nil; control = nil; loading = false; failed(); return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + (guarded ? 255.0 : 20.0)) { [weak self] in
            guard let self = self, self.generation == id, self.child === p, self.loading, self.control != nil, !self.closing else { return }
            self.startupFailure("The local session did not finish starting in time.")
        }
        DispatchQueue.global(qos: .userInitiated).async {
            var data = Data()
            var complete = false
            while data.count < 512 {
                let byte = output.fileHandleForReading.readData(ofLength: 1)
                if byte.isEmpty { break }
                if byte.first == 10 { complete = true; break }
                data.append(byte)
            }
            guard complete, let line = String(data: data, encoding: .utf8), let url = URL(string: line),
                  url.scheme == "http", url.host == "127.0.0.1", let port = url.port, (1...65535).contains(port), url.path == "/",
                  url.user == nil, url.password == nil, url.query == nil, (url.fragment?.count ?? 0) >= 32 else {
                guard !data.isEmpty || complete else { return }
                DispatchQueue.main.async {
                    guard self.generation == id, self.control != nil, !self.closing, p.isRunning else { return }
                    self.startupFailure("The local session returned an invalid startup response.")
                }
                return
            }
            DispatchQueue.main.async {
                guard self.generation == id, self.control != nil, !self.closing else { return }
                self.open(url)
            }
        }
    }

    private func startupFailure(_ detail: String) {
        guard !startupFailed, !closing, nextSession == nil else { return }
        startupFailed = true
        stop()
        loading = false
        #if SMOKE
        finishSmoke(false)
        #else
        window.title = "Clauck Studio — startup failed"
        if ask("Studio could not start", detail + " Retry will wait for the previous local process to finish safely.", "Retry") { replaceSession() }
        #endif
    }
    private func failed() {
        #if !SMOKE
        if readinessAttempt != nil { cancelUpdate("The editor stopped. No installation was attempted.") }
        #endif
        #if SMOKE
        finishSmoke(false)
        #else
        origin = nil
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "studioSnapshot")
        web?.navigationDelegate = nil
        web?.uiDelegate = nil
        web = nil
        dispatchTicket = nil
        checkingSave = false
        window.contentView = nil
        window.title = "Clauck Studio — stopped"
        _ = ask("The local session stopped", "Check the graph file, your private workspace permissions and the system Python installation. Open a graph or start a standard session to retry.")
        #endif
    }
    private func open(_ url: URL) {
        origin = url
        let c = WKWebViewConfiguration()
        c.websiteDataStore = .nonPersistent()
        confirmedSnapshot = savedDigest
        c.userContentController.add(self, name: "studioSnapshot")
        let new = WKWebView(frame: window.contentView?.bounds ?? NSRect(x:0,y:0,width:1300,height:800), configuration: c)
        new.navigationDelegate = self
        new.uiDelegate = self
        window.contentView = new
        web = new
        new.load(URLRequest(url: url))
    }
    #if !SMOKE
    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        guard view === web, !closing else { return }
        loading = false
        window.title = guarded ? "Clauck Studio — guarded session" : "Clauck Studio"
        readChannel(interactive: false)
    }
    #endif
    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        guard view === web, !closing else { return }
        if loading { startupFailure("The editor could not connect to the local session.") }
        else { _ = ask("Navigation failed", "The current editor remains open. Check your changes before trying again.") }
    }
    func webView(_ view: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        guard view === web, !closing else { return }
        recoverEditor("The editor could not finish loading.")
    }
    func webViewWebContentProcessDidTerminate(_ view: WKWebView) {
        guard view === web, !closing else { return }
        recoverEditor("The editor process stopped. Unsaved edits may have been lost.")
    }
    // Accept a local reference only. A restart verifies both the file and its
    // digest again in the private workspace before it can appear in the editor.
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let base = origin, let view = web, view === message.webView,
              message.name == "studioSnapshot", message.frameInfo.isMainFrame,
              message.frameInfo.securityOrigin.protocol == base.scheme,
              message.frameInfo.securityOrigin.host == base.host,
              message.frameInfo.securityOrigin.port == base.port,
              let pin = message.body as? String else { return }
        if pin.isEmpty { confirmedSnapshot = nil }
        else if pin.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil {
            confirmedSnapshot = pin
        }
    }
    private func recoverEditor(_ detail: String) {
        #if !SMOKE
        if readinessAttempt != nil { cancelUpdate("The editor stopped. No installation was attempted.") }
        #endif
        if loading { startupFailure(detail); return }
        #if SMOKE
        finishSmoke(false)
        #else
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "studioSnapshot")
        web?.navigationDelegate = nil
        web?.uiDelegate = nil
        web = nil
        checkingSave = false
        dispatchTicket = nil
        window.contentView = nil
        window.title = "Clauck Studio — editor unavailable"
        let source = confirmedSnapshot.map { "the last confirmed snapshot " + String($0.prefix(12)) } ?? "the starter graph"
        savedDigest = confirmedSnapshot
        if savedDigest == nil { graphURL = nil }
        if ask("Editor unavailable", detail + " Reopen " + source + " after active work settles? Check Graphs for any later save.", "Reopen") {
            replaceSession()
        }
        #endif
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url, let base = origin, webView === web else { decisionHandler(.cancel); return }
        if action.shouldPerformDownload && url.absoluteString.hasPrefix("blob:http://127.0.0.1:" + String(base.port!) + "/") {
            decisionHandler(.download); return
        }
        guard action.targetFrame?.isMainFrame == true, url.scheme == base.scheme, url.host == base.host,
              url.port == base.port, url.path == "/", url.query == nil, url.user == nil, url.password == nil
        else { decisionHandler(.cancel); return }
        decisionHandler(.allow)
    }
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        guard ["json","zip"].contains((suggestedFilename as NSString).pathExtension.lowercased()),
              suggestedFilename == (suggestedFilename as NSString).lastPathComponent else { completionHandler(nil); return }
        let panel = NSSavePanel()
        panel.nameFieldStringValue = suggestedFilename
        panel.message = "Keep private material out of shared folders. Choose a new filename."
        if panel.runModal() == .OK, let url = panel.url, !FileManager.default.fileExists(atPath:url.path) {
            completionHandler(url)
        } else { completionHandler(nil) }
    }
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard frame.isMainFrame else { completionHandler(nil); return }
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json, .zip, .plainText, UTType(filenameExtension:"md") ?? .text]
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        completionHandler(panel.runModal() == .OK ? panel.urls : nil)
    }
    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool)->Void) {
        completionHandler(frame.isMainFrame && ask("Clauck Studio", message, "Continue"))
    }
    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        if frame.isMainFrame { _ = ask("Clauck Studio",message) }
        completionHandler()
    }
    func windowShouldClose(_ sender: NSWindow) -> Bool { NSApp.terminate(nil); return false }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if detached { return .terminateNow }
        if closing { return .terminateLater }
        #if !SMOKE
        if applyingBuild { return .terminateCancel }
        #endif
        if child == nil && web == nil { return .terminateNow }
        #if !SMOKE
        if checkingSave { return .terminateCancel }
        if !quitApproved {
            guard ask("Close Studio?", "Unsaved edits will close. Active runs pause after the current work settles. You can reopen saved definitions and journals later.", "Quit") else { return .terminateCancel }
            if web != nil && !loading {
                afterSaveCheck { [weak self] _ in
                    guard let self = self else { return }
                    self.quitApproved = true
                    NSApp.terminate(nil)
                }
                return .terminateCancel
            }
        }
        quitApproved = false
        #endif
        if child == nil { return .terminateNow }
        closing = true
        nextSession = nil
        stop()
        return .terminateLater
    }

    #if SMOKE
    private var tested = false
    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        guard view === web else { return }
        loading = false
        probe(view)
    }
    private func probe(_ view: WKWebView) {
        if ProcessInfo.processInfo.environment["CLAUCK_TEST_BUILDER"] == "1" {
            probeBuilder(view)
            return
        }
        if ProcessInfo.processInfo.environment["CLAUCK_TEST_ARCHIVE"] == "1" {
            probeArchive(view)
            return
        }
        if !showInbox && ProcessInfo.processInfo.environment["CLAUCK_TEST_SAVE"] == "1" {
            probeSave(view)
            return
        }
        let script = showInbox ? """
        (()=>{
          const id = k => document.getElementById(k)
          if(id('inboxCount').textContent !== '2')return false
          if(id('ticket0')) { id('ticket0').click();return false; }
          return document.querySelectorAll('#responseBody .question').length === 2 &&
                 document.querySelectorAll('#responseBody input:checked').length === 0 &&
                 !!id('reviewAnswers') && !!id('later')
        })()
        """ : """
        (()=>{if(document.querySelectorAll('#nodes .node').length!==5)return false;
        if(!document.querySelector('dialog[open]'))document.getElementById('validate').click();
        return document.getElementById('heading').textContent==='Graph is valid';})()
        """
        view.evaluateJavaScript(script) { value, error in
            if value as? Bool == true { self.finishSmoke(true) }
            else if error != nil { self.finishSmoke(false) }
            else { DispatchQueue.main.asyncAfter(deadline: .now()+0.2) { self.probe(view) } }
        }
    }
    private func probeBuilder(_ view: WKWebView) {
        // Exercise the real composer and optional local preview without selecting
        // an account, calling a model, saving a proposal or starting a workflow.
        let script = #"""
        (()=>{
          const id=k=>document.getElementById(k)
          if (!document.querySelector('#nodes [data-node=card]')) return 'waiting'
          const draft=name=>{
            id('intent').value='New script pack receives card. Use op documents. Set the exact JSON below.\n'+
              JSON.stringify({version:1,documents:{[name]:'/card'}})
            id('intent').dispatchEvent(new Event('input'))
          }
          switch(window.builderStep||0){
            case 0:
              id('mode').value='codex'
              id('mode').dispatchEvent(new Event('change'))
              draft('../Bad.md')
              window.builderStep=1
              break
            case 1:
              if (!id('draftInfo').textContent.includes('../Bad.md')) break
              id('locateIssue').click()
              const text=id('intent')
              if(text.value.slice(text.selectionStart,text.selectionEnd)!=='../Bad.md')return 'failed'
              draft('00-START.md')
              window.builderStep=2
              break
            case 2:
              if(!id('draftInfo').textContent.includes('checked locally'))break
              id('reviewSend').click()
              window.builderStep=3
              break
            case 3:
              if(!id('confirmSend')||id('confirmSend').disabled)break
              if(!id('outbound').textContent.includes('"attachedFiles"'))return 'failed'
              id('dontSend').click()
              return id('intent').value.includes('00-START.md') && !id('modal').open ? 'passed' : 'failed'
          }
          return 'waiting'
        })()
        """#
        view.evaluateJavaScript(script) { value, error in
            switch value as? String {
            case "passed": self.finishSmoke(true)
            case "waiting": DispatchQueue.main.asyncAfter(deadline: .now()+0.2) { self.probe(view) }
            default: self.finishSmoke(false)
            }
        }
    }
    private func probeArchive(_ view: WKWebView) {
        // Exercise file selection, local replay, and review history in WebKit.
        guard let home = ProcessInfo.processInfo.environment["CLAUCK_TEST_HOME"],
              let raw = try? Data(contentsOf: URL(fileURLWithPath: home).appendingPathComponent("evidence.zip")),
              raw.count <= 3_000_000 else { finishSmoke(false); return }
        let script = """
        (()=>{
          const id=k=>document.getElementById(k)
          if(!document.querySelector('#nodes .node')) return 'waiting'
          if(!window.archiveStarted){
            window.archiveStarted=true
            ArchiveReader.open()
            const transfer=new DataTransfer()
            const bytes=Uint8Array.from(atob('\(raw.base64EncodedString())'),c=>c.charCodeAt(0))
            transfer.items.add(new File([bytes],'evidence.zip',{type:'application/zip'}))
            const file=id('archiveFile')
            file.files=transfer.files
            file.dispatchEvent(new Event('change'))
            id('verifyArchive').click()
            return 'waiting'
          }
          if(id('error')&&!id('error').hidden) return 'failed'
          if(!id('archiveView')) return 'waiting'
          if(!id('approvedDocs0')) return 'failed'
          id('archivePage1').click()
          if(!document.querySelector('#showChecks summary')) return 'failed'
          id('retiredChecks').click()
          return document.querySelector('#showChecks summary') ? 'ok' : 'failed'
        })()
        """
        view.evaluateJavaScript(script) { value, error in
            guard view === self.web else { return }
            if error == nil && value as? String == "waiting" {
                DispatchQueue.main.asyncAfter(deadline: .now()+0.15) { self.probeArchive(view) }
            } else {
                self.finishSmoke(error == nil && value as? String == "ok")
            }
        }
    }
    private func probeSave(_ view: WKWebView) {
        let script = """
        (()=>{
          const id = k => document.getElementById(k)
          if(document.querySelectorAll('#nodes .node').length !== 5) return "waiting"
          if(document.body.dataset.savedDigest) return "saved"
          if(window.studioSavePending) return "waiting"
          if(window.saveTestStarted) return "failed"
          window.saveTestStarted = true
          id("save").click()
          return window.studioSavePending ? "waiting" : "failed"
        })()
        """
        view.evaluateJavaScript(script) { value, error in
            guard view === self.web else { return }
            if error != nil { self.finishSmoke(false); return }
            switch value as? String {
            case "waiting":
                DispatchQueue.main.asyncAfter(deadline: .now()+0.1) { self.probeSave(view) }
            case "saved":
                self.afterSaveCheck { pin in
                    guard let pin = pin else { self.finishSmoke(false); return }
                    guard pin == self.confirmedSnapshot else { self.finishSmoke(false); return }
                    if let previous = self.savedDigest {
                        if previous == pin { print("Native WebKit saved and reopened the same graph after process replacement.") }
                        self.finishSmoke(previous == pin)
                    } else {
                        self.savedDigest = pin
                        self.replaceSession()
                    }
                }
            default: self.finishSmoke(false)
            }
        }
    }
    private func finishSmoke(_ success: Bool) {
        if tested { return }
        tested = true
        let result = ProcessInfo.processInfo.environment["CLAUCK_TEST_BUILDER"] == "1" ?
            "Native WebKit checked an unsafe path, selected it, accepted a numbered name and cancelled the preview." :
                    ProcessInfo.processInfo.environment["CLAUCK_TEST_ARCHIVE"] == "1" ?
            "Native WebKit verified the archive and opened current and superseded assessments." :
                       showInbox ? "Native WebKit opened two pending decisions and inspected the first." :
                                 "Native WebKit opened and validated the default graph."
        if ProcessInfo.processInfo.environment["CLAUCK_TEST_SAVE"] != "1" || !success {
            print(success ? result : "Native validation failed.")
        }
        if !success { try? control?.fileHandleForWriting.close(); exit(1) }
        NSApp.terminate(nil)
    }
    #endif
}

let app = NSApplication.shared
let delegate = Window()
app.delegate = delegate
app.run()
