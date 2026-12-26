import Foundation
import MoonpoolPortalWeb
import WebKit

/// C10: the host app has a client and a web view of its own for the service of its mini
/// apps. iOS keeps the cookies and the passwords of `URLSession.shared` for the whole app,
/// and the web view uses the default store.
@MainActor
final class HostClients {
    private let browser = WKWebView()
    private let places: [String: String]

    init(stage: StageController, places: [String: String]) {
        self.places = places
        stage.add(browser)
    }

    /// Each of the two gets a cookie and sends it with its next request, and the client logs in with its password.
    func signIn() async throws -> Section {
        // An earlier run may have left something.
        HTTPCookieStorage.shared.removeCookies(since: .distantPast)
        await WKWebsiteDataStore.default().removeData(ofTypes: [WKWebsiteDataTypeCookies], modifiedSince: .distantPast)
        rememberPassword()
        browser.load(URLRequest(url: URL(string: url("page"))!))
        let page = try await wait(for: "the host's page") {
            let read = "document.readyState === 'complete' && document.title ? [document.title, document.cookie] : null"
            return try? await browser.evaluateJavaScript(read) as? [String]
        }
        return [
            "page": page, "seed": try await request(url("seed")), "before": try await request(url("before")),
            "fetchBefore": try await fetch(url("fetchBefore")), "login": try await request(url("login")),
        ]
    }

    /// They still send their own, and nothing of a mini app has come to them or to its web view.
    func signedIn(_ apps: [String]) async throws -> Section {
        var stores = ["shared": HTTPCookieStorage.shared.cookies ?? []]
        stores["default"] = await WKWebsiteDataStore.default().httpCookieStore.allCookies()
        for app in apps {
            let store = WKWebsiteDataStore(forIdentifier: MiniAppIdentity(app)!.storeID)
            stores[app] = await store.httpCookieStore.allCookies()
        }
        return [
            "stores": stores.mapValues { cookies in cookies.map { "\($0.name)=\($0.value)" }.sorted() },
            "after": try await request(url("after")), "fetchAfter": try await fetch(url("fetchAfter")),
            "challenge": try await request(url("challenge")),
        ]
    }

    /// With the client of the host app. Returns the status.
    func request(_ address: String) async throws -> Int {
        let (_, response) = try await URLSession.shared.data(from: URL(string: address)!)
        return (response as! HTTPURLResponse).statusCode
    }

    private func url(_ step: String) -> String { "\(places["main"]!)/s?case=C10-host&step=\(step)" }

    private func fetch(_ address: String) async throws -> Int {
        let status = try await browser.callAsyncJavaScript(
            "return (await fetch(address)).status", arguments: ["address": address], contentWorld: .page
        )
        return status as! Int
    }

    /// For every way in which the service asks a mini app for one. `URLSession` gives it to whoever may use the storage.
    private func rememberPassword() {
        for place in ["main", "second"] {
            let service = URL(string: places[place]!)!
            for method in [NSURLAuthenticationMethodHTTPBasic, NSURLAuthenticationMethodHTTPDigest] {
                let space = URLProtectionSpace(
                    host: service.host()!, port: service.port!, protocol: service.scheme, realm: "a", authenticationMethod: method
                )
                URLCredentialStorage.shared.setDefaultCredential(
                    URLCredential(user: "host", password: "secret", persistence: .forSession), for: space
                )
            }
        }
    }
}
