import WebKit

/// Serves only the fixture owner's read-only marker document on an identified store.
@MainActor final class HostMarker: NSObject, WKURLSchemeHandler {
    let url: URL
    let challenge = UUID().uuidString
    private let html: String
    private(set) var loads = 0
    private(set) var unexpectedRequests = 0

    init(origin: String, template: String) {
        url = URL(string: origin + "/host-marker")!
        html = template.replacingOccurrences(of: "PUBLIC_NONCE", with: challenge)
    }

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard task.request.httpMethod == "GET", task.request.url == url, loads == 0 else {
            unexpectedRequests += 1
            task.didFailWithError(URLError(.unsupportedURL))
            return
        }
        loads += 1
        let headers = ["Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"]
        task.didReceive(HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: headers)!)
        task.didReceive(Data(html.utf8))
        task.didFinish()
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}
