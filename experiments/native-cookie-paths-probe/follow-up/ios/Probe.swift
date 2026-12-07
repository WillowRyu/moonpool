import Security
import UIKit
import WebKit

/// The fixture's native resource loader owns every redirect request.
final class StaticImages: NSObject, URLSessionTaskDelegate, WKNavigationDelegate {
    private static let start = [
        "direct": "/static/direct.gif", "approved": "/static/redirect-approved",
        "path": "/static/redirect-path", "other": "/static/redirect-other",
        "encoded": "/static/redirect-encoded",
    ]
    private static let allowed = Set(start.values).union(["/static/final.gif"])
    private let origin: URL
    private let run: String
    private let anchor: SecCertificate
    private lazy var session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.httpCookieAcceptPolicy = .never
        config.httpShouldSetCookies = false
        config.urlCredentialStorage = nil
        config.urlCache = nil
        return URLSession(configuration: config, delegate: self, delegateQueue: nil)
    }()

    init(origin: URL, run: String, anchor: SecCertificate) {
        self.origin = origin
        self.run = run
        self.anchor = anchor
    }

    func close() {
        session.invalidateAndCancel()
    }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        validateServer(challenge, completionHandler)
    }

    @MainActor func webView(_ webView: WKWebView, didReceive challenge: URLAuthenticationChallenge,
                            completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        validateServer(challenge, completionHandler)
    }

    private func validateServer(_ challenge: URLAuthenticationChallenge,
                                _ completionHandler: (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        let space = challenge.protectionSpace
        guard space.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              space.host == origin.host, space.port == origin.port, let trust = space.serverTrust else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        if SecTrustSetAnchorCertificates(trust, [anchor] as CFArray) == errSecSuccess,
           SecTrustSetAnchorCertificatesOnly(trust, true) == errSecSuccess, SecTrustEvaluateWithError(trust, nil) {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        completionHandler(.rejectProtectionSpace, nil)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    private func allowed(_ url: URL, query: String) -> Bool {
        guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return false }
        return parts.scheme == "https" && parts.host == origin.host && parts.port == origin.port &&
            parts.user == nil && parts.password == nil && parts.fragment == nil &&
            Self.allowed.contains(parts.percentEncodedPath) && parts.percentEncodedQuery == query
    }

    func get(_ name: String, redirectCheck: (URL, Bool) -> Void) async throws -> Data? {
        guard let path = Self.start[name] else { return nil }
        let query = "run=\(run)&case=\(name)"
        var url = URL(string: path + "?" + query, relativeTo: origin)?.absoluteURL
        for hop in 0..<5 {
            guard let current = url else { return nil }
            let permitted = allowed(current, query: query)
            if hop > 0 { redirectCheck(current, permitted) }
            guard permitted else { return nil }
            var request = URLRequest(url: current)
            request.httpShouldHandleCookies = false
            let (bytes, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse else { return nil }
            if [301, 302, 303, 307, 308].contains(http.statusCode),
               let location = http.value(forHTTPHeaderField: "Location") {
                url = URL(string: location, relativeTo: current)?.absoluteURL
                continue
            }
            guard http.statusCode == 200 && http.mimeType == "image/gif" else { return nil }
            return bytes
        }
        return nil
    }
}

private let replacementKinds: Set<String> = ["blank-navigation", "srcdoc-navigation"]
private let redirectSuffix = "-redirects"

private func baseDocumentKind(_ kind: String) -> String {
    kind.hasSuffix(redirectSuffix) ? String(kind.dropLast(redirectSuffix.count)) : kind
}

@MainActor final class ImageScheme: NSObject, WKURLSchemeHandler {
    private let origin: String
    private let script: String
    private let images: StaticImages
    private var active: [ObjectIdentifier: Task<Void, Never>] = [:]

    private let policy: String?
    private let documentKind: String
    private let baseKind: String
    private let channel: String
    private let storeFixture: (phase: String, script: String)?
    private let requestTarget: String
    private(set) var redirectChecks: [[String: Any]] = []
    private(set) var documents: [String: String] = [:]

    init(origin: String, script: String, images: StaticImages, policy: String?, requestTarget: String, documentKind: String, channel: String,
         storeFixture: (phase: String, script: String)? = nil) {
        self.storeFixture = storeFixture
        self.channel = channel
        self.documentKind = documentKind
        self.baseKind = baseDocumentKind(documentKind)
        self.policy = policy
        self.requestTarget = requestTarget
        self.origin = origin
        self.script = script
        self.images = images
    }

    private func finish(_ task: WKURLSchemeTask, _ url: URL, _ type: String, _ data: Data, policy: String? = nil) {
        var headers = ["Content-Type": type, "Cache-Control": "no-store"]
        headers["Content-Security-Policy"] = policy
        let response = HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: headers)!
        if policy != nil { documents[url.path] = response.value(forHTTPHeaderField: "Content-Security-Policy") }
        task.didReceive(response)
        task.didReceive(data)
        task.didFinish()
    }

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url, task.request.httpMethod == "GET",
              origin == "\(url.scheme ?? "")://\(url.host ?? "")" else {
            task.didFailWithError(URLError(.unsupportedURL))
            return
        }
        if let policy {
            let isImage = url.path == "/image/direct" || (documentKind.hasSuffix(redirectSuffix)
                && ["/image/approved", "/image/path"].contains(url.path))
            let allowedPath = isImage || ["/entry", "/child"].contains(url.path)
                || (baseKind == "nested" && url.path == "/grandchild")
            guard url.absoluteString == origin + url.path, allowedPath else {
                task.didFailWithError(URLError(.unsupportedURL))
                return
            }
            if !isImage {
                let target = requestTarget.replacingOccurrences(of: "&", with: "&amp;")
                var body = "<body data-kind='\(documentKind)' data-channel='\(channel)' data-target='\(target)'><script>\(script)</script>"
                if url.path == "/entry" {
                    switch baseKind {
                    case "srcdoc":
                        let attribute = ("<!doctype html>" + body).replacingOccurrences(of: "&", with: "&amp;")
                            .replacingOccurrences(of: "\"", with: "&quot;")
                        body = "<iframe srcdoc=\"\(attribute)\"></iframe>"
                    case "served", "nested": body = "<iframe src='/child'></iframe>"
                    default: break
                    }
                } else if baseKind == "nested" && url.path == "/child" {
                    body = "<iframe src='/grandchild'></iframe>"
                } else if replacementKinds.contains(baseKind) {
                    let marker = baseKind == "srcdoc-navigation" ? "before-srcdoc" : "before-blank"
                    body = "<p id='\(marker)'>Before navigation</p>"
                }
                if let storeFixture {
                    let entry = url.path == "/entry"
                    let frame = entry ? "<iframe src='/child'></iframe>" : ""
                    let network = !entry && storeFixture.phase != "seed" ? script : ""
                    body = "<body data-phase='\(storeFixture.phase)' data-target='\(target)'>\(frame)"
                        + "<script>\(storeFixture.script)\n\(network)</script>"
                }
                finish(task, url, "text/html; charset=utf-8", Data(("<!doctype html><meta charset=utf-8>" + body).utf8),
                       policy: policy)
                return
            }
        }
        if url.path == "/images" {
            let html = """
                <!doctype html><meta charset=utf-8><meta http-equiv="Content-Security-Policy"
                content="default-src 'none'; script-src 'unsafe-inline'; img-src 'self'; worker-src 'none'">
                <script>\(script)</script>
                """
            finish(task, url, "text/html; charset=utf-8", Data(html.utf8))
            return
        }
        guard url.path.hasPrefix("/image/") else {
            task.didFailWithError(URLError(.unsupportedURL))
            return
        }
        let name = String(url.path.dropFirst("/image/".count))
        let key = ObjectIdentifier(task as AnyObject)
        active[key] = Task {
            var checks: [[String: Any]] = []
            let bytes = try? await images.get(name) { next, permitted in
                checks.append(["image": name, "target": next.absoluteString, "allowed": permitted])
            }
            guard !Task.isCancelled, active.removeValue(forKey: key) != nil else { return }
            if documentKind.hasSuffix(redirectSuffix) { redirectChecks.append(contentsOf: checks) }
            if let bytes { finish(task, url, "image/gif", bytes) }
            else { task.didFailWithError(URLError(.resourceUnavailable)) }
        }
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {
        active.removeValue(forKey: ObjectIdentifier(task as AnyObject))?.cancel()
    }
}

@MainActor final class Controller: UIViewController {
    let run: String
    let base: String

    let mode: String?
    let storePhase: String?
    let documentKind: String
    let channel: String

    init(run: String, base: String, mode: String?, documentKind: String, channel: String, storePhase: String?) {
        self.storePhase = storePhase
        self.channel = channel
        self.documentKind = documentKind
        self.mode = mode
        self.run = run
        self.base = base
        super.init(nibName: nil, bundle: nil)
    }

    required init?(coder: NSCoder) { fatalError() }

    override func viewDidLoad() {
        super.viewDidLoad()
        Task { await execute() }
    }

    private func sources(_ store: WKWebsiteDataStore, includeCookies: Bool = true) async -> [String: Bool] {
        let records: Bool = await withCheckedContinuation { resume in
            store.fetchDataRecords(ofTypes: [WKWebsiteDataTypeCookies]) { resume.resume(returning: !$0.isEmpty) }
        }
        if !includeCookies { return ["records": records] }
        let cookies: Bool = await withCheckedContinuation { resume in
            store.httpCookieStore.getAllCookies { resume.resume(returning: !$0.isEmpty) }
        }
        return ["records": records, "cookies": cookies]
    }

    private func denyCookies(_ store: WKWebsiteDataStore) async -> Bool {
        await withCheckedContinuation { resume in
            store.httpCookieStore.setCookiePolicy(.disallow) { resume.resume() }
        }
        return await withCheckedContinuation { resume in
            store.httpCookieStore.getCookiePolicy { resume.resume(returning: $0 == .disallow) }
        }
    }

    private func cookieReadback(_ store: WKWebsiteDataStore) async -> String {
        let cookies: [HTTPCookie] = await withCheckedContinuation { resume in
            store.httpCookieStore.getAllCookies { resume.resume(returning: $0) }
        }
        let found = cookies.contains { $0.name == "mp_managed" && $0.value == run
            && $0.domain == "cookie-witness.invalid" && $0.path == "/preserved/" && $0.isHTTPOnly && $0.isSecure
            && !$0.isSessionOnly && ($0.expiresDate ?? .distantPast) > Date() }
        return found ? "mp_managed=" + run : ""
    }

    private func plantCookie(_ store: WKWebsiteDataStore) async throws -> [String: Any] {
        let denied: Bool = await withCheckedContinuation { resume in
            store.httpCookieStore.getCookiePolicy { resume.resume(returning: $0 == .disallow) }
        }
        guard denied, let cookie = HTTPCookie.cookies(withResponseHeaderFields: [
            "Set-Cookie": "mp_managed=\(run); Path=/preserved/; Secure; HttpOnly; Max-Age=86400"
        ], for: URL(string: "https://cookie-witness.invalid/preserved/")!).first, !cookie.isSessionOnly,
              (cookie.expiresDate ?? .distantPast) > Date() else {
            throw NSError(domain: "FixtureCookieSetup", code: 1)
        }
        await withCheckedContinuation { resume in
            store.httpCookieStore.setCookie(cookie) { resume.resume() }
        }
        let immediate = await cookieReadback(store)
        let afterWrite = await sources(store)
        let started = ProcessInfo.processInfo.systemUptime
        try await Task.sleep(nanoseconds: 45_000_000_000)
        return ["callback": true, "immediateReadback": immediate, "sourcesAfterWrite": afterWrite,
                "settledSeconds": ProcessInfo.processInfo.systemUptime - started,
                "readback": await cookieReadback(store), "policyDisallowed": denied]
    }

    private func readPreservedState(_ store: WKWebsiteDataStore, id: UUID, origin: String) async throws -> [String: Any] {
        let before = await cookieReadback(store)
        let file = Bundle.main.bundleURL.appendingPathComponent("Fixtures/host-marker.html")
        let page = HostMarker(origin: origin, template: try String(contentsOf: file, encoding: .utf8))
        let config = WKWebViewConfiguration()
        config.websiteDataStore = store
        config.setURLSchemeHandler(page, forURLScheme: "moonpool")
        let inspector = WKWebView(frame: view.bounds, configuration: config)
        guard inspector.configuration.websiteDataStore.identifier == id else { throw URLError(.cannotOpenFile) }
        view.addSubview(inspector)
        defer { inspector.stopLoading(); inspector.removeFromSuperview() }
        inspector.load(URLRequest(url: page.url))
        var witness = try await observe(inspector, result: "window.c09HostMarker")
        guard witness["nonce"] as? String == page.challenge, witness["url"] as? String == page.url.absoluteString,
              witness["origin"] as? String == origin, page.loads == 1, page.unexpectedRequests == 0 else {
            throw NSError(domain: "UntrustedMarkerReadback", code: 1)
        }
        witness["store"] = id.uuidString
        witness["challenge"] = page.challenge
        witness["hostLoads"] = page.loads
        witness["unexpectedRequests"] = page.unexpectedRequests
        witness["cookieBefore"] = before
        witness["cookieAfter"] = await cookieReadback(store)
        return witness
    }

    private func observe(_ web: WKWebView, result: String) async throws -> [String: Any] {
        for _ in 0..<140 {
            if let text = try? await web.evaluateJavaScript("JSON.stringify(\(result) || null)") as? String,
               let value = try? JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any] {
                return value
            }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        throw NSError(domain: "ImageObservationDeadline", code: 1)
    }

    private func execute() async {
        var report: [String: Any] = ["run": run, "platform": "ios", "release": UIDevice.current.systemVersion,
                                     "complete": false, "errors": [] as [String]]
        defer { writeReport(report) }
        if let storePhase { report["storePhase"] = storePhase }
        if let mode {
            report["mode"] = mode
            report["documentKind"] = documentKind
            report["channel"] = channel
            report["pid"] = ProcessInfo.processInfo.processIdentifier
        }
        // Initialize WebKit before the first store operation.
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let initializer = WKWebView(frame: .zero, configuration: config)
        defer { withExtendedLifetime(initializer) {} }
        do {
            guard run.range(of: "^[a-z0-9-]{1,48}$", options: .regularExpression) != nil,
                  let url = URL(string: base), let port = url.port, base == "https://localhost:\(port)" else {
                throw URLError(.unsupportedURL)
            }
            let files = Bundle.main.bundleURL.appendingPathComponent("Fixtures")
            let der = try Data(contentsOf: files.appendingPathComponent("ca.der"))
            guard let anchor = SecCertificateCreateWithData(nil, der as CFData) else {
                throw URLError(.serverCertificateHasUnknownRoot)
            }
            guard ["fetch", "xhr", "beacon", "socket", "eventsource"].contains(channel) else { throw URLError(.badURL) }
            guard mode == nil || mode == "control" || mode == "guarded" else { throw URLError(.badURL) }
            let baseKind = baseDocumentKind(documentKind)
            guard ["served", "srcdoc", "blank", "nested"].contains(baseKind) || replacementKinds.contains(baseKind) else { throw URLError(.badURL) }
            let scriptFile = mode == nil ? "images.js" : "child.js"
            let script = try String(contentsOf: files.appendingPathComponent(scriptFile), encoding: .utf8)
            let origin = "moonpool://com.example.paths." + (mode == nil ? run : "child")
            let resource = StaticImages(origin: url, run: run, anchor: anchor)
            defer { resource.close() }
            let seedStore = storePhase == "seed"
            let root = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
            let recordURL = root.appendingPathComponent("owned-store-\(run).json")
            var storeID = UUID()
            var prior = ""
            var storeFixture: (phase: String, script: String)?
            if let storePhase {
                guard ["seed", "reopen", "missing-cookie-result", "missing-record", "write-cookie", "present-cookie"].contains(storePhase), mode != nil, documentKind == "served", channel == "fetch"
                else { throw URLError(.badURL) }
                if seedStore {
                    guard !FileManager.default.fileExists(atPath: recordURL.path) else { throw URLError(.cannotCreateFile) }
                } else {
                    let data = try Data(contentsOf: recordURL)
                    guard let record = try JSONSerialization.jsonObject(with: data) as? [String: String],
                          let uuid = UUID(uuidString: record["store"] ?? ""), let binding = record["binding"]
                    else { throw NSError(domain: "MissingOwnedStore", code: 1) }
                    // The never-loaded initializer above establishes the measured safe enumeration order.
                    let present = (await WKWebsiteDataStore.allDataStoreIdentifiers).contains(uuid)
                    report["registeredStorePresent"] = present
                    guard present else { throw NSError(domain: "RegisteredStoreMissing", code: 1) }
                    storeID = uuid
                    if storePhase == "missing-record" {
                        report["withheldRecord"] = binding
                    } else {
                        prior = binding
                    }
                }
                storeFixture = (storePhase, try String(contentsOf: files.appendingPathComponent("reopen.js"), encoding: .utf8))
            }
            let store = WKWebsiteDataStore(forIdentifier: storeID)
            let guest = WKWebViewConfiguration()
            guest.websiteDataStore = store
            let channelOrigin = channel == "socket" ? "wss://localhost:\(port)" : base
            let connect = mode == "control" ? channelOrigin : "'none'"
            let policy = "default-src 'none'; script-src 'unsafe-inline'; frame-src \(origin); "
                + "worker-src 'none'; img-src 'self'; connect-src \(connect); base-uri 'none'"
            let loader = ImageScheme(origin: origin, script: script, images: resource, policy: mode == nil ? nil : policy,
                                     requestTarget: "\(channelOrigin)/child-\(channel)?run=\(run)&case=\(channel)",
                                     documentKind: documentKind, channel: channel, storeFixture: storeFixture)
            guest.setURLSchemeHandler(loader, forURLScheme: "moonpool")
            let web = WKWebView(frame: view.bounds, configuration: guest)
            defer { withExtendedLifetime(web) {} }
            if mode != nil {
                guard store.identifier == storeID, web.configuration.websiteDataStore.identifier == storeID,
                      store.isPersistent else { throw URLError(.cannotOpenFile) }
                web.navigationDelegate = resource
                report["store"] = storeID.uuidString
                report["base"] = base
            }
            let disallowed = await denyCookies(store)
            let before = await sources(store, includeCookies: storePhase != "missing-cookie-result")
            var evidence = before
            evidence["policyDisallowed"] = disallowed
            let presence = cookiePresence(evidence)
            let empty = presence == .empty
            var admission: [String: Any] = ["empty": presence == .unknown ? NSNull() as Any : empty,
                                           "presence": String(describing: presence), "policyDisallowed": disallowed, "sources": before]
            report["admission"] = admission
            let binding = ["owned-v1", storeID.uuidString, origin, policy, UIDevice.current.systemVersion,
                           "WebKit-custom-scheme"].joined(separator: "\n")
            if storePhase != nil {
                let matched = prior == binding
                report["priorRecord"] = prior
                report["expectedRecord"] = binding
                report["recordMatched"] = matched
                let eligible = seedStore ? prior.isEmpty : matched
                if !seedStore {
                    let present: Bool = await withCheckedContinuation { resume in
                        store.fetchDataRecords(ofTypes: [WKWebsiteDataTypeIndexedDBDatabases]) { resume.resume(returning: !$0.isEmpty) }
                    }
                    // Custom-scheme IndexedDB may be omitted by the data-record API.
                    report["indexedDBListed"] = present
                }
                report["guestLoads"] = 0
                if storePhase == "write-cookie" {
                    guard eligible && disallowed && empty else { throw NSError(domain: "IneligibleCookieWriter", code: 1) }
                    report["verdict"] = "host-write"
                    report["documents"] = loader.documents
                    report["cookieWrite"] = try await plantCookie(store)
                    report["complete"] = true
                    return
                }
                if !eligible || !disallowed || !empty {
                    report["verdict"] = "refuse"
                    if storePhase == "present-cookie" && matched && presence == .present {
                        var preserved = try await readPreservedState(store, id: storeID, origin: origin)
                        let data = try Data(contentsOf: recordURL)
                        let actual = try JSONDecoder().decode([String: String].self, from: data)
                        preserved["recordUnchanged"] = actual == ["store": storeID.uuidString, "binding": binding]
                        report["preservation"] = preserved
                    }
                    report["documents"] = loader.documents
                    report["complete"] = true
                    return
                }
                report["verdict"] = "allow"
            }
            guard disallowed && empty else { throw NSError(domain: "StoreAdmissionRefused", code: 1) }
            view.addSubview(web)
            if storePhase != nil { report["guestLoads"] = 1 }
            web.load(URLRequest(url: URL(string: origin + (mode == nil ? "/images" : "/entry"))!))
            if storePhase != nil {
                let entry = try await observe(web, result: "window.c09Store")
                let child = try await observe(web, result: "window.frames[0]?.c09Store")
                report["workers"] = ["entry": entry, "child": child]
                for (path, witness) in [("/entry", entry), ("/child", child)] {
                    guard witness["error"] == nil, witness["url"] as? String == origin + path,
                          witness["origin"] as? String == origin, witness["registrationAvailable"] as? Bool == false,
                          loader.documents[path] == policy else { throw NSError(domain: "IncompleteWorkerEvidence", code: 1) }
                }
                if seedStore {
                    let after = await sources(store)
                    admission["afterSources"] = after
                    admission["afterEmpty"] = !after.values.contains(true)
                    report["admission"] = admission
                    guard !after.values.contains(true), child["before"] is NSNull, let marker = child["marker"] as? String,
                          marker.range(of: "^[a-f0-9]{32}$", options: .regularExpression) != nil else {
                        throw NSError(domain: "InvalidSeedInventory", code: 1)
                    }
                    let data = try JSONSerialization.data(withJSONObject: ["store": storeID.uuidString, "binding": binding])
                    try data.write(to: recordURL, options: .atomic)
                    report["recorded"] = try Data(contentsOf: recordURL) == data
                    report["documents"] = loader.documents
                    report["complete"] = true
                    return
                }
            }
            if mode != nil && replacementKinds.contains(baseKind) {
                report["navigation"] = try await observe(web, result: "window.c09Navigation")
            }
            let frame = baseKind == "nested" ? "window.frames[0]?.frames[0]" : "window.frames[0]"
            let result = mode == nil ? "window.c09Images" : frame + "?.c09Child"
            let observation = try await observe(web, result: result)
            let after = await sources(store)
            report["guest"] = observation
            if mode == nil {
                report["worker"] = ["state": observation["serviceWorker"] as? Bool == false ? "unsupported" : "unverified"]
            } else {
                report["documents"] = loader.documents
                if documentKind.hasSuffix(redirectSuffix) { report["redirectChecks"] = loader.redirectChecks }
            }
            report["admission"] = ["empty": empty, "presence": String(describing: presence), "policyDisallowed": disallowed, "sources": before,
                                    "afterEmpty": !after.values.contains(true), "afterSources": after]
            report["complete"] = true
        } catch {
            report["errors"] = [String(describing: error)]
        }
    }

    private func writeReport(_ report: [String: Any]) {
        let output = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("report.json")
        if let bytes = try? JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys]) {
            try? bytes.write(to: output, options: .atomic)
        }
    }
}

@main @MainActor final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        let args = ProcessInfo.processInfo.arguments
        func value(_ key: String) -> String { args[args.firstIndex(of: key)! + 1] }
        let window = UIWindow(frame: UIScreen.main.bounds)
        window.rootViewController = Controller(run: value("--run"), base: value("--base"),
                                               mode: args.contains("--mode") ? value("--mode") : nil,
                                               documentKind: args.contains("--document") ? value("--document") : "served",
                                               channel: args.contains("--channel") ? value("--channel") : "fetch",
                                               storePhase: args.contains("--store-phase") ? value("--store-phase") : nil)
        self.window = window
        window.makeKeyAndVisible()
        return true
    }
}
