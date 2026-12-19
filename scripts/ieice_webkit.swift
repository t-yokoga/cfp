import AppKit
import WebKit

struct SchedulePage: Encodable {
    let url: String
    let html: String
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

func officialProgramme(_ url: URL?) -> Bool {
    guard let url else { return false }
    return url.scheme == "https" && url.host == "ken.ieice.org" &&
        url.path == "/ken/program/index.php" && url.user == nil && url.password == nil
}

final class Capture: NSObject, WKNavigationDelegate {
    let view: WKWebView

    override init() {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        view = WKWebView(frame: NSRect(x: 0, y: 0, width: 900, height: 700), configuration: configuration)
        super.init()
        view.navigationDelegate = self
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if navigationAction.targetFrame?.isMainFrame == true &&
            !officialProgramme(navigationAction.request.url) {
            decisionHandler(.cancel)
            fail("IEICE redirected away from its public programme")
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if navigationResponse.isForMainFrame {
            guard let response = navigationResponse.response as? HTTPURLResponse,
                  (200...299).contains(response.statusCode) else {
                decisionHandler(.cancel)
                let status = (navigationResponse.response as? HTTPURLResponse)?.statusCode
                fail(status.map { "IEICE returned HTTP \($0)" } ?? "Unexpected IEICE response")
            }
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard officialProgramme(webView.url), let url = webView.url else {
            fail("IEICE did not load a public programme page")
        }
        webView.evaluateJavaScript("document.documentElement.outerHTML") { result, error in
            guard let html = result as? String, !html.isEmpty else {
                fail(error?.localizedDescription ?? "IEICE returned an empty page")
            }
            do {
                FileHandle.standardOutput.write(try JSONEncoder().encode(SchedulePage(url: url.absoluteString, html: html)))
                exit(0)
            } catch {
                fail(error.localizedDescription)
            }
        }
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        fail(error.localizedDescription)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        fail(error.localizedDescription)
    }
}

guard CommandLine.arguments.count == 2, let url = URL(string: CommandLine.arguments[1]),
      officialProgramme(url) else {
    fail("Supply an official IEICE programme URL")
}
let application = NSApplication.shared
application.setActivationPolicy(.prohibited)
let capture = Capture()
capture.view.load(URLRequest(url: url))
DispatchQueue.main.asyncAfter(deadline: .now() + 25) { fail("IEICE browser request timed out") }
application.run()
