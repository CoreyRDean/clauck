import AppKit
import WebKit
import UniformTypeIdentifiers

// The native window owns only the loopback session it starts.
final class Window: NSObject, NSApplicationDelegate, NSWindowDelegate,
                    WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate {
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
        #endif
        do {
            if let file = try pathOption("--open") { graphURL = URL(fileURLWithPath: file) }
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
        app.addItem(.separator())
        add(app,"Hide Clauck Studio","h",#selector(NSApplication.hide(_:)))
        add(app,"Quit Clauck Studio","q",#selector(NSApplication.terminate(_:)))
        let file = group("File")
        add(file,"Open Graph…","o",#selector(openGraph), to: self)
        add(file,"Save Graph","s",#selector(saveGraph), to: self)
        file.addItem(.separator())
        add(file,"Start Guarded Session…","",#selector(useTrial), to: self)
        add(file,"Return to Standard Session…","",#selector(standard), to: self)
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

    @objc private func saveGraph() {
        web?.evaluateJavaScript("document.activeElement?.blur();if(!document.querySelector('dialog[open]'))document.getElementById('save').click()")
    }
    @objc private func undoGraph() {
        web?.evaluateJavaScript("if(document.activeElement.matches('input,textarea'))document.execCommand('undo');else if(!document.querySelector('dialog[open]'))document.getElementById('undo').click()")
    }
    @objc private func redoGraph() {
        web?.evaluateJavaScript("if(document.activeElement.matches('input,textarea'))document.execCommand('redo');else if(!document.querySelector('dialog[open]'))document.getElementById('redo').click()")
    }
    @objc private func inbox() {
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
    private func confirmRestart() -> Bool {
        return !closing && !loading && (web == nil || ask("Start a new local session?",
            "Save changes first. Unsaved edits will close. Active runs will pause after work already in progress.", "Continue"))
    }
    @objc private func openGraph() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        guard panel.runModal() == .OK, let url = panel.url, confirmRestart() else { return }
        graphURL = url
        savedDigest = nil
        guarded = false
        replaceSession()
    }
    @objc private func useTrial() { switchMode(true) }
    @objc private func standard() { switchMode(false) }

    private func switchMode(_ trial: Bool) {
        guard !loading, !closing else { return }
        guard let view = web else { guarded = trial; replaceSession(); return }
        view.evaluateJavaScript("document.body.dataset.savedDigest || ''") { [weak self] value, error in
            guard let self = self, self.web === view, !self.closing, !self.loading else { return }
            let pin = value as? String ?? ""
            let saved = pin.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil
            let message = saved ? "Studio will reopen your saved graph. Unsaved changes will close." :
                                  "Studio will reload the original file or starter graph. Save first to reopen an edited graph."
            guard self.ask("Start a new local session?", message + " Active work will pause at its next checkpoint.", "Continue") else { return }
            self.savedDigest = saved ? pin : nil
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
        web?.navigationDelegate = nil
        web?.uiDelegate = nil
        window.contentView = nil
        web = nil
        window.title = "Clauck Studio — saving checkpoints"
        loading = true
        try? control?.fileHandleForWriting.close()
        control = nil
    }

    private func start() {
        guard let resource = Bundle.main.resourceURL else { return }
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
                self.child = nil
                self.loading = false
                self.control = nil
                if self.closing { NSApp.reply(toApplicationShouldTerminate: true); return }
                if let next = self.nextSession { self.nextSession = nil; next(); return }
                if self.guarded && process.terminationStatus == 0 && self.web == nil {
                    self.guarded = false
                    self.start()
                } else { self.failed() }
            }
        }
        do { try p.run() } catch {
            child = nil; control = nil; loading = false; failed(); return
        }
        DispatchQueue.global(qos: .userInitiated).async {
            var data = Data()
            while data.count < 512 {
                let byte = output.fileHandleForReading.readData(ofLength: 1)
                if byte.isEmpty || byte.first == 10 { break }
                data.append(byte)
            }
            guard let line = String(data: data, encoding: .utf8), let url = URL(string: line),
                  url.scheme == "http", url.host == "127.0.0.1", url.port != nil, url.path == "/",
                  url.user == nil, url.password == nil, url.query == nil, (url.fragment?.count ?? 0) >= 32 else { return }
            DispatchQueue.main.async {
                guard self.generation == id, self.control != nil, !self.closing else { return }
                self.open(url)
            }
        }
    }

    private func failed() {
        #if SMOKE
        finishSmoke(false)
        #else
        origin = nil
        window.title = "Clauck Studio — stopped"
        _ = ask("The local session stopped", "Check the graph file, your private workspace permissions and the system Python installation. Open a graph or start a standard session to retry.")
        #endif
    }
    private func open(_ url: URL) {
        origin = url
        let c = WKWebViewConfiguration()
        c.websiteDataStore = .nonPersistent()
        let new = WKWebView(frame: window.contentView?.bounds ?? NSRect(x:0,y:0,width:1300,height:800), configuration: c)
        new.navigationDelegate = self
        new.uiDelegate = self
        window.contentView = new
        web = new
        loading = false
        window.title = guarded ? "Clauck Studio — guarded session" : "Clauck Studio"
        new.load(URLRequest(url: url))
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
        panel.allowedContentTypes = [.json, .plainText, UTType(filenameExtension:"md") ?? .text]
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
        if closing { return .terminateLater }
        if child == nil && web == nil { return .terminateNow }
        #if !SMOKE
        guard ask("Close Studio?", "Unsaved edits will close. Active runs pause after the current work settles. You can reopen saved definitions and journals later.", "Quit") else { return .terminateCancel }
        #endif
        if child == nil { return .terminateNow }
        closing = true
        stop()
        return .terminateLater
    }

    #if SMOKE
    private var tested = false
    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) { probe(view) }
    private func probe(_ view: WKWebView) {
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
    private func finishSmoke(_ success: Bool) {
        if tested { return }
        tested = true
        let result = showInbox ? "Native WebKit opened two pending decisions and inspected the first." :
                                 "Native WebKit opened and validated the default graph."
        print(success ? result : "Native validation failed.")
        if !success { try? control?.fileHandleForWriting.close(); exit(1) }
        NSApp.terminate(nil)
    }
    #endif
}

let app = NSApplication.shared
let delegate = Window()
app.delegate = delegate
app.run()
