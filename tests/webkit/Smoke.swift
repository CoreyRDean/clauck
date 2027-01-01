// Test-only WebKit host. The fixture supplies one loopback URL over stdin.
import AppKit
import WebKit

struct Input: Decodable {
    let url: URL
    let script: String
    let width: Int
    let height: Int
}

@MainActor
final class Driver: NSObject, WKNavigationDelegate {
    let input: Input
    let view: WKWebView
    let window: NSWindow
    var started = false

    init(_ input: Input) {
        self.input = input
        let bounds = NSRect(x: 0, y: 0, width: input.width, height: input.height)
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        let monitor = """
        window.smokeErrors = [];
        addEventListener('error', e => smokeErrors.push(e.message || e.target.tagName), true);
        addEventListener('unhandledrejection', e => smokeErrors.push(String(e.reason)));
        for (const name of ['alert','prompt','confirm']) {
            window[name] = () => { smokeErrors.push('Unexpected ' + name); return false; };
        }
        """
        config.userContentController.addUserScript(WKUserScript(
            source: monitor, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        view = WKWebView(frame: bounds, configuration: config)
        window = NSWindow(contentRect: bounds, styleMask: .borderless, backing: .buffered, defer: false)
        super.init()
        window.contentView = view
        view.navigationDelegate = self
        // Keep the window off screen. Capture only web content with takeSnapshot.
        view.load(URLRequest(url: input.url))
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        guard !started, action.targetFrame?.isMainFrame == true,
              action.request.url == input.url else {
            decisionHandler(.cancel)
            fail("Unexpected navigation")
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        started = true
        let script = """
        try {
          const result = await (async () => {
            \(input.script)
          })();
          if (!result || typeof result !== 'object') throw Error('Expected a JSON result');
          if (window.smokeErrors.length) throw Error(window.smokeErrors.join(' | '));
          return JSON.stringify({ok:true,result});
        } catch (e) {
          return JSON.stringify({ok:false,error:String(e),errors:window.smokeErrors});
        }
        """
        view.callAsyncJavaScript(script, arguments: [:], in: nil, in: .page) { outcome in
            switch outcome {
            case .failure(let error): self.fail("Script failed (\(error._code))")
            case .success(let value):
                guard let json = value as? String else { self.fail("Missing report") }
                self.capture(json)
            }
        }
    }

    func capture(_ report: String) {
        let config = WKSnapshotConfiguration()
        config.afterScreenUpdates = true
        view.takeSnapshot(with: config) { image, error in
            guard let bytes = image?.tiffRepresentation,
                  let pixels = NSBitmapImageRep(data: bytes),
                  let png = pixels.representation(using: .png, properties: [:]) else {
                self.fail("Capture failed")
            }
            do {
                try png.write(to: URL(fileURLWithPath: "view.png"), options: .withoutOverwriting)
                FileHandle.standardOutput.write(Data((report + "\n").utf8))
                exit(0)
            } catch { self.fail("Cannot write view.png") }
        }
    }

    func fail(_ reason: String) -> Never {
        FileHandle.standardError.write(Data((reason + "\n").utf8))
        exit(1)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { fail("Web content exited") }
    func webView(_ view: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        fail("Navigation failed")
    }
    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) { fail("Could not load fixture") }
}

guard let input = try? JSONDecoder().decode(Input.self, from: FileHandle.standardInput.readDataToEndOfFile()),
      input.url.scheme == "http", input.url.host == "127.0.0.1", input.url.port != nil,
      input.url.user == nil, input.url.password == nil, input.url.path == "/",
      input.url.fragment?.count == 43, (320...3000).contains(input.width),
      (320...2400).contains(input.height) else { exit(2) }
let application = NSApplication.shared
application.setActivationPolicy(.prohibited)
let driver = Driver(input)
DispatchQueue.main.asyncAfter(deadline: .now() + 40) { driver.fail("WebKit timed out") }
application.run()
