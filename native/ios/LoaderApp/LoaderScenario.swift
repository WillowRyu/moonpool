import CryptoKit
import Foundation
import JavaScriptCore
import MoonpoolPortalWeb
import WebKit
import os

private let appA = "com.example.loader.a"
private let appB = "com.example.loader.b"
private let appBig = "com.example.loader.big"
private let insideText = "inside the package"
private let outsideText = "outside the package"

struct ScenarioFailure: Error {
    let detail: String
}

/// Runs the stages of IL02–IL14 in order and writes one report.
@MainActor
final class LoaderScenario {
    private let run: String
    private let guarded: String
    private let control: String
    private let stage: StageController
    private let bundle = Bundle.main.resourceURL!.appending(path: "moonpool-apps")
    private let box = FileManager.default.temporaryDirectory.appending(path: "t39-\(UUID().uuidString)")
    private let records = FileRegistrationStore()
    private let stores = WebKitStores()
    private let web: PortalWeb
    private var report: [String: Any]

    init(run: String, guarded: String, control: String, stage: StageController) {
        self.run = run
        self.guarded = guarded
        self.control = control
        self.stage = stage
        web = PortalWeb(registry: PortalRegistry(records: records, stores: stores))
        let environment = ProcessInfo.processInfo.environment
        report = ["run": run, "device": [
            "os": UIDevice.current.systemVersion,
            "model": environment["SIMULATOR_MODEL_IDENTIFIER"] ?? "device",
            "name": environment["SIMULATOR_DEVICE_NAME"] ?? "device",
        ]]
    }

    func execute() async {
        let stages: [(String, () async throws -> Void)] = [
            ("identities", identities), ("manifests", manifests), ("loader", loader), ("files", files),
            ("registryModel", registryModel), ("registry", registry), ("refusals", refusals),
            ("origins", origins), ("portals", portals), ("tasks", tasks),
        ]
        var seconds: [String: Double] = [:]
        do {
            try FileManager.default.createDirectory(at: box, withIntermediateDirectories: true)
            for (name, body) in stages {
                stage.show("T39 / \(run) / \(name)")
                let start = ContinuousClock.now
                do { try await body() } catch {
                    report["error"] = ["stage": name, "detail": redacted(String(describing: error))]
                    throw error
                }
                seconds[name] = (ContinuousClock.now - start) / .seconds(1)
            }
            report["records"] = try records.bindings().map(json)
        } catch {
            stage.show("T39 / \(run) / stopped")
        }
        try? FileManager.default.removeItem(at: box)
        report["seconds"] = seconds
        report["complete"] = true
        do {
            let data = try JSONSerialization.data(withJSONObject: report, options: [.sortedKeys, .withoutEscapingSlashes])
            try data.write(to: .documentsDirectory.appending(path: "t39-report.json"), options: .atomic)
            stage.show("T39 / \(run) / \(report["error"] == nil ? "complete" : "stopped")")
        } catch {
            stage.show("T39 / \(run) / no report: \(error)")
        }
    }

    // MARK: IL02, IL03, IL05

    /// One shared manifest text holds an unpaired surrogate, which neither JSONSerialization nor the UTF-8 of
    /// a real file can carry. It is replaced by its JSON escape, which means the same.
    private func vectors(_ name: String) throws -> [String: Any] {
        let text = try String(contentsOf: Bundle.main.resourceURL!.appending(path: name), encoding: .utf8)
        let read = JSContext()?.evaluateScript(#"""
            (text) => JSON.parse(text, (name, value) => name !== 'text' ? value
                : value.replace(/\p{Surrogate}/gu, (unit) => '\\u' + unit.charCodeAt(0).toString(16)))
            """#)
        guard let object = read?.call(withArguments: [text])?.toDictionary() as? [String: Any] else {
            throw ScenarioFailure(detail: name)
        }
        return object
    }

    private func ids() throws -> [String] {
        let shared = try vectors("t38-vectors.json")["identities"] as! [[String: Any]]
        return shared.map { $0["id"] as! String } + (try vectors("t39-vectors.json")["identities"] as! [String])
    }

    private func identities() throws {
        report["identities"] = try ids().map { id -> [String: Any] in
            guard let identity = MiniAppIdentity(id) else { return ["id": id, "valid": false] }
            let url = URLComponents(string: identity.origin + "/")
            let port = url?.port.map(String.init)
            let parts = [url?.scheme, url?.encodedHost, port, url?.user, url?.path].map { $0 ?? "nil" }
            return ["id": id, "valid": true, "origin": identity.origin, "store": identity.storeID.uuidString,
                    "foundation": parts.joined(separator: "|")]
        }
    }

    private func manifests() throws {
        let all = try ["t38-vectors.json", "t39-vectors.json"].flatMap { try vectors($0)["manifests"] as! [[String: Any]] }
        report["manifests"] = all.map { vector -> [String: Any] in
            var entry: [String: Any] = ["name": vector["name"]!, "valid": false]
            do throws(PackageManifest.Failure) {
                let manifest = try PackageManifest(Data((vector["text"] as! String).utf8))
                entry.merge(["valid": true, "id": manifest.id, "entry": manifest.entry]) { $1 }
            } catch {
                switch error {
                case .invalid(let field): entry["field"] = field
                case .unrepresentableEntry: entry["field"] = "unrepresentable"
                case .notUTF8: entry["field"] = "notUTF8"
                }
            }
            return entry
        }
    }

    private func loader() throws {
        let vectors = try vectors("t39-vectors.json")
        var loaders: [String: PackageLoader] = [:]
        for (name, app) in vectors["apps"] as! [String: [String: String]] {
            loaders[name] = try packageLoader(app["id"]!, bundle.appending(path: app["root"]!))
        }
        report["loader"] = try (vectors["loader"] as! [[String: Any]]).map { vector -> [String: Any] in
            let response = loaders[vector["loader"] as! String]!
                .respond(method: vector["method"] as! String, url: vector["url"] as! String)
            return ["name": vector["name"]!, "headers": response.headers].merging(try outcome(response)) { $1 }
        }
    }

    private func packageLoader(_ id: String, _ root: URL) throws -> PackageLoader {
        guard let identity = MiniAppIdentity(id), let loader = PackageLoader(identity: identity, packageRoot: root) else {
            throw ScenarioFailure(detail: "no loader for \(id)")
        }
        return loader
    }

    private func outcome(_ response: LoaderResponse) throws -> [String: Any] {
        ["status": response.status, "bodySha256": sha256(try response.body?.readToEnd() ?? Data())]
    }

    private func sha256(_ data: Data) -> String {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }

    // MARK: IL12

    private func write(_ text: String, _ path: String) throws {
        let url = box.appending(path: path)
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data(text.utf8).write(to: url)
    }

    private func link(_ path: String, to target: String) throws {
        guard symlink(target, box.appending(path: path).path) == 0 else { throw ScenarioFailure(detail: "symlink \(path)") }
    }

    /// Runs `body` on one thread while another repeats `work`. Returns when both have ended.
    private func whileRepeating<Result: Sendable>(
        _ work: @escaping @Sendable () -> Void, _ body: @escaping @Sendable () -> Result
    ) async throws -> Result {
        let rounds = OSAllocatedUnfairLock(initialState: 0)
        let repeater = Task.detached {
            while !Task.isCancelled {
                work()
                rounds.withLock { $0 += 1 }
            }
        }
        try await wait("the other thread") { rounds.withLock { $0 } > 0 }
        let result = await Task.detached(operation: body).value
        repeater.cancel()
        await repeater.value
        return result
    }

    private func files() async throws {
        try write(insideText, "pkg/real/inside.txt")
        try write(insideText, "pkg/한글.txt".precomposedStringWithCanonicalMapping)
        try write(outsideText, "outside/secret.txt")
        try write(outsideText, "pkg-sibling/secret.txt")
        try write("x", "pkg/folder.txt/x.txt")
        try write("x", "pkg/unreadable.txt")
        guard chmod(box.appending(path: "pkg/unreadable.txt").path, 0) == 0,
              mkfifo(box.appending(path: "pkg/pipe.txt").path, 0o600) == 0 else { throw ScenarioFailure(detail: "special files") }
        try link("pkg-link", to: "pkg")
        for (path, target) in [
            ("link-inside.txt", "real/inside.txt"), ("dir-inside", "real"),
            // Both lead back inside, but only the first one's outside directory exists.
            ("through-existing.txt", "../pkg-sibling/../pkg/real/inside.txt"),
            ("through-missing.txt", "../pkg-missing/../pkg/real/inside.txt"),
            ("link-outside.txt", "../outside/secret.txt"), ("dir-outside", "../outside"),
            ("absolute.txt", box.appending(path: "outside/secret.txt").path),
            ("sibling.txt", "../pkg-sibling/secret.txt"), ("chain.txt", "link-outside.txt"),
            ("dangling.txt", "missing.txt"), ("loop.txt", "loop.txt"),
        ] { try link("pkg/\(path)", to: target) }

        let loader = try packageLoader(appA, box.appending(path: "pkg"))
        func get(_ loader: PackageLoader, _ path: String) throws -> [String: Any] {
            try outcome(loader.respond(method: "GET", url: "moonpool://\(appA)/\(path)"))
        }
        let decomposed = "한글.txt".decomposedStringWithCanonicalMapping.utf8.map { String(format: "%%%02X", $0) }.joined()
        var cases: [String: Any] = [:]
        for (name, path) in [
            "real": "real/inside.txt", "decomposedName": decomposed, "linkInside": "link-inside.txt",
            "linkedDirectoryInside": "dir-inside/inside.txt", "linkThroughExistingDirectory": "through-existing.txt",
            "linkThroughMissingDirectory": "through-missing.txt", "linkOutside": "link-outside.txt",
            "absoluteLinkOutside": "absolute.txt", "linkedDirectoryOutside": "dir-outside/secret.txt",
            "linkToSiblingPrefix": "sibling.txt", "chainOutside": "chain.txt", "danglingLink": "dangling.txt",
            "loop": "loop.txt", "fifo": "pipe.txt", "directoryNamedLikeAFile": "folder.txt", "unreadable": "unreadable.txt",
        ] { cases[name] = try get(loader, path) }
        cases["rootThroughLink"] = try get(packageLoader(appA, box.appending(path: "pkg-link")), "real/inside.txt")

        // A different directory takes the registered path after the loader was made.
        try write(insideText, "updated/file.txt")
        let updated = try packageLoader(appA, box.appending(path: "updated"))
        try FileManager.default.moveItem(at: box.appending(path: "updated"), to: box.appending(path: "moved"))
        try write(outsideText, "updated/file.txt")
        cases["replacedRoot"] = try get(updated, "file.txt")

        report["files"] = [
            "cases": cases, "race": try await race(loader), "hardLink": try await hardLink(loader),
            "noDescriptorLeft": ["existing": noDescriptorLeft(loader, "real/inside.txt"), "missing": noDescriptorLeft(loader, "none.txt")],
            "outsideReadable": sha256(try Data(contentsOf: box.appending(path: "outside/secret.txt"))),
        ]
    }

    /// Another thread keeps exchanging two names: a file, or a directory, of the package and a link to its
    /// counterpart outside. Both names always exist, so a request is only refused because it met the link.
    private func race(_ loader: PackageLoader) async throws -> [String: Int] {
        try write(insideText, "pkg/swap.txt")
        try link("pkg/swap.txt.other", to: "../outside/secret.txt")
        try write(insideText, "pkg/swap/secret.txt")
        try link("pkg/swap.other", to: "../outside")
        let package = box.appending(path: "pkg").path
        return try await whileRepeating({
            for name in ["swap.txt", "swap"] {
                renamex_np("\(package)/\(name)", "\(package)/\(name).other", UInt32(RENAME_SWAP))
            }
        }) {
            var counts = ["served": 0, "refused": 0, "leaked": 0, "other": 0]
            let deadline = ContinuousClock.now + .seconds(3)
            while ContinuousClock.now < deadline {
                for path in ["swap.txt", "swap/secret.txt"] {
                    let response = loader.respond(method: "GET", url: "moonpool://\(appA)/\(path)")
                    let body = response.body.flatMap { try? $0.readToEnd() }.map { String(decoding: $0, as: UTF8.self) }
                    switch (response.status, body) {
                    case (_, outsideText): counts["leaked"]! += 1
                    case (200, insideText): counts["served"]! += 1
                    case (404, nil): counts["refused"]! += 1
                    default: counts["other"]! += 1
                    }
                }
            }
            return counts
        }
    }

    /// A package file has a second name outside, which something else keeps opening.
    private func hardLink(_ loader: PackageLoader) async throws -> [String: Int] {
        try write(insideText, "pkg/shared.txt")
        let other = box.appending(path: "outside/shared.txt").path
        guard Darwin.link(box.appending(path: "pkg/shared.txt").path, other) == 0 else { throw ScenarioFailure(detail: "hard link") }
        return try await whileRepeating({ close(Darwin.open(other, O_RDONLY)) }) {
            let statuses = (0..<5000).map { _ in loader.respond(method: "GET", url: "moonpool://\(appA)/shared.txt").status }
            return ["requests": statuses.count, "served": statuses.count { $0 == 200 }]
        }
    }

    /// The status of a request made while the process has no free file descriptor.
    private func noDescriptorLeft(_ loader: PackageLoader, _ path: String) -> Int {
        var limit = rlimit()
        getrlimit(RLIMIT_NOFILE, &limit)
        let free = Darwin.open("/dev/null", O_RDONLY)
        close(free)
        var none = limit
        none.rlim_cur = rlim_t(free)
        setrlimit(RLIMIT_NOFILE, &none)
        defer { setrlimit(RLIMIT_NOFILE, &limit) }
        return loader.respond(method: "GET", url: "moonpool://\(appA)/\(path)").status
    }

    // MARK: IL04

    private func bind(_ registry: PortalRegistry, _ id: String) async -> String {
        do {
            return try await registry.bind(MiniAppIdentity(id)!) ? "created" : "verified"
        } catch {
            return String(describing: error)
        }
    }

    private func registryModel() async {
        let id = "com.example.loader.model"
        var results: [String: Any] = [:]
        for (name, model) in [
            "createThenVerify": RegistryModel(), "notListed": RegistryModel(storeAppears: false),
        ] {
            results[name] = model.report([await bind(model.registry, id), await bind(model.registry, id)])
        }
        let failing = RegistryModel(writeFails: true)
        results["failedWrite"] = failing.report([await bind(failing.registry, id)])
        let model = RegistryModel()
        // Two registries over the same data, as two parts of one host might make them.
        async let one = bind(model.registry, id)
        async let two = bind(model.registry, id)
        results["simultaneous"] = model.report(await [one, two].sorted())
        report["registryModel"] = results
    }

    private func registry() async throws {
        func binding(_ name: String, origin: String? = nil, store: UUID? = nil, rule: String? = nil) -> StoredBinding {
            let identity = MiniAppIdentity("com.example.loader.\(name)")!
            return StoredBinding(id: identity.id, origin: origin ?? identity.origin, store: store ?? identity.storeID,
                                 rule: rule ?? PackageLoader.storeRule)
        }
        let zero = UUID(uuid: (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0))
        let owned = MiniAppIdentity("com.example.loader.owned")!
        let cases: [(name: String, app: String, records: [StoredBinding]?, exists: Bool)] = [
            ("orphanStore", "orphan", [], true),
            ("missingStore", "lost", [binding("lost")], false),
            ("otherStore", "moved", [binding("moved", store: zero)], false),
            ("otherOrigin", "rekeyed", [binding("rekeyed", origin: "moonpool://com.example.old")], true),
            ("duplicateRecord", "twice", [binding("twice"), binding("twice")], true),
            ("foreignOwner", "owned", [binding("usurper", store: owned.storeID)], true),
            ("otherRule", "ruleless", [binding("ruleless", rule: "")], true),
            ("corruptRecords", "corrupt", nil, false),
            ("unwritableRecords", "unwritable", [], false),
            ("unreadableFolder", "unreadable", [], false),
        ]
        var results: [String: Any] = [:]
        for test in cases {
            let identity = MiniAppIdentity("com.example.loader.\(test.app)")!
            let folder = box.appending(path: "registry/\(test.name)")
            let file = folder.appending(path: "records.json")
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            if let records = test.records {
                if !records.isEmpty { try JSONEncoder().encode(records).write(to: file) }
            } else {
                try Data("not records".utf8).write(to: file)
            }
            if test.name == "unwritableRecords" { chmod(folder.path, 0o500) }
            if test.name == "unreadableFolder" { chmod(folder.path, 0o300) }
            if test.exists, await !stores.create(identity.storeID) { throw ScenarioFailure(detail: "no store for \(test.name)") }

            let store = FileRegistrationStore(file: file)
            func state(_ listed: Set<UUID>) -> [String: Any] {
                ["records": (try? store.bindings().map(json)) ?? NSNull(), "storeListed": listed.contains(identity.storeID)]
            }
            let (bytes, listed) = (try? Data(contentsOf: file), await stores.identifiers())
            let before = state(listed)
            let outcome = await bind(PortalRegistry(records: store, stores: stores), identity.id)
            let after = await stores.identifiers()
            results[test.name] = [
                "id": identity.id, "outcome": outcome, "before": before, "after": state(after),
                "fileUnchanged": bytes == (try? Data(contentsOf: file)),
                "otherStoresChanged": listed != after,
            ]
            chmod(folder.path, 0o700)
        }
        report["registry"] = results
    }

    private func manifest(_ id: String, entry: String = "index.html") -> String {
        """
        {"manifestVersion": 1, "id": "\(id)", "name": "T39", "version": "1.0.0", "entry": "\(entry)", \
        "protocolVersion": "0.2", "permissions": []}
        """
    }

    private func refusals() async throws {
        func id(_ name: String) -> String { "com.example.loader.\(name)" }
        try write("x", "refusals/file")
        try write("x", "refusals/empty/x.txt")
        try write(manifest(id("outsidemanifest")), "outside/moonpool.json")
        try write("x", "refusals/linked/index.html")
        try link("refusals/linked/moonpool.json", to: "../../outside/moonpool.json")
        try write(manifest(id("lonesurrogate"), entry: "\\ud800.html"), "refusals/surrogate/moonpool.json")
        try write("", "refusals/latin/moonpool.json")
        var latin = Data(manifest(id("notutf8")).utf8)
        latin.replaceSubrange(latin.range(of: Data("T39".utf8))!, with: [0xe9])
        try latin.write(to: box.appending(path: "refusals/latin/moonpool.json"))

        let cases: [(name: String, id: String, root: URL)] = [
            ("invalidId", "Com.example.loader", bundle.appending(path: appA)),
            ("missingRoot", id("missingroot"), box.appending(path: "refusals/none")),
            ("fileRoot", id("fileroot"), box.appending(path: "refusals/file")),
            ("remoteRoot", id("remoteroot"), URL(string: "https://example.invalid/package")!),
            ("missingManifest", id("missingmanifest"), box.appending(path: "refusals/empty")),
            ("outsideManifest", id("outsidemanifest"), box.appending(path: "refusals/linked")),
            ("notUtf8Manifest", id("notutf8"), box.appending(path: "refusals/latin")),
            ("invalidManifest", id("broken"), bundle.appending(path: id("broken"))),
            ("foreignManifest", id("mismatch"), bundle.appending(path: appA)),
            ("unrepresentableEntry", id("lonesurrogate"), box.appending(path: "refusals/surrogate")),
        ]
        var results: [String: Any] = [:]
        for test in cases {
            var outcome = "opened"
            do { _ = try await web.open(MiniAppRegistration(id: test.id, packageRoot: test.root)) } catch {
                outcome = String(describing: error)
            }
            let store = MiniAppIdentity(test.id)?.storeID
            let listed = await stores.identifiers()
            results[test.name] = [
                "outcome": outcome, "recorded": try records.bindings().contains { $0.id == test.id },
                "storeListed": store.map(listed.contains) ?? false,
            ]
        }
        report["refusals"] = results
    }

    // MARK: IL02, IL04, IL06–IL11

    private struct Opened {
        let portal: Portal
        let log: RequestLog
        let watcher: PageWatcher
    }

    private func open(_ id: String, _ root: URL) async throws -> Opened {
        let log = RequestLog()
        let watcher = PageWatcher()
        let portal = try await web.open(MiniAppRegistration(id: id, packageRoot: root)) { RecordingHandler(loader: $0, log: log) }
        portal.webView.navigationDelegate = watcher
        stage.add(portal.webView)
        try await wait("\(id) to load") { watcher.isFinished }
        return Opened(portal: portal, log: log, watcher: watcher)
    }

    private func wait(_ what: String, seconds: Double = 15, until done: () -> Bool) async throws {
        let deadline = ContinuousClock.now + .seconds(seconds)
        while !done() {
            guard ContinuousClock.now < deadline else { throw ScenarioFailure(detail: "timed out waiting for \(what)") }
            try await Task.sleep(for: .milliseconds(10))
        }
    }

    /// A page's answer as JSON text, which unlike its value may cross actors.
    private struct Answer: Sendable {
        let json: String
        var value: Any { get throws { try JSONSerialization.jsonObject(with: Data(json.utf8), options: .fragmentsAllowed) } }
    }

    private func ask(_ webView: WKWebView, _ script: String, _ arguments: [String: Any] = [:]) async throws -> Answer {
        let answer = try await webView.callAsyncJavaScript(
            "return JSON.stringify(await (async () => { \(script) })())", arguments: arguments, contentWorld: .page
        )
        guard let json = answer as? String else { throw ScenarioFailure(detail: "no answer from the page") }
        return Answer(json: json)
    }

    private func dismiss(_ opened: Opened) {
        opened.portal.close()
        opened.portal.webView.removeFromSuperview()
    }

    /// Every unusual valid id serves a real page at exactly its own origin.
    private func origins() async throws {
        var results: [[String: Any]] = []
        for (index, id) in try ids().enumerated() where MiniAppIdentity(id) != nil && ![appA, appB].contains(id) {
            try write(manifest(id), "origins/\(index)/moonpool.json")
            try write("<!doctype html><title>origin</title>", "origins/\(index)/index.html")
            let opened = try await open(id, box.appending(path: "origins/\(index)"))
            let page = try await ask(opened.portal.webView, """
                const response = await fetch('index.html');
                return { locationOrigin: location.origin, selfOrigin: self.origin, fetch: response.status };
                """)
            results.append(["id": id, "page": try page.value, "store": identifier(opened.portal)])
            dismiss(opened)
        }
        report["origins"] = results
    }

    private func identifier(_ portal: Portal) -> String {
        portal.webView.configuration.websiteDataStore.identifier?.uuidString ?? "none"
    }

    private func describe(_ opened: Opened, page: Any) -> [String: Any] {
        [
            "created": opened.portal.created, "store": identifier(opened.portal),
            "persistent": opened.portal.webView.configuration.websiteDataStore.isPersistent,
            "entryURL": opened.portal.entryURL.absoluteString, "url": opened.portal.webView.url?.absoluteString ?? "none",
            "requests": opened.log.requests, "responses": opened.watcher.responses,
            "mainFailures": opened.watcher.mainFailures, "page": page,
        ]
    }

    private func portals() async throws {
        let root = bundle.appending(path: appA)
        let file = root.appending(path: "control.png").absoluteString
        let a = try await open(appA, root)
        let b = try await open(appB, bundle.appending(path: appB))

        // The control is the same package, page and loader without the policy
        // header, in a WebView of the test's own that keeps nothing.
        let log = RequestLog()
        let watcher = PageWatcher()
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let handler = RecordingHandler(loader: try packageLoader(appA, root), log: log, removesPolicy: true)
        configuration.setURLSchemeHandler(handler, forURLScheme: "moonpool")
        let unguarded = WKWebView(frame: .zero, configuration: configuration)
        unguarded.navigationDelegate = watcher
        stage.add(unguarded)
        unguarded.load(URLRequest(url: a.portal.entryURL))
        try await wait("the control to load") { watcher.isFinished }

        let probe = "return await probe(remote, page, file);"
        async let guardedPage = ask(a.portal.webView, probe, ["remote": guarded, "page": "a", "file": file])
        async let controlPage = ask(unguarded, probe, ["remote": control, "page": "control", "file": file])
        let pages = try await (guardedPage, controlPage)

        let again = try await open(appA, root)
        let shared = try await ask(again.portal.webView, "return { origin: location.origin, stored: localStorage.getItem('t39-owner') };")
        report["portals"] = [
            "a": describe(a, page: try pages.0.value),
            "b": describe(b, page: try await ask(b.portal.webView, "return probe();").value),
            "aAgain": describe(again, page: try shared.value),
            "control": ["page": try pages.1.value, "requests": log.requests, "responses": watcher.responses],
        ]
        [a, b, again].forEach(dismiss)
        unguarded.removeFromSuperview()
        report["excludedFromBackup"] = try excludedFromBackup()
    }

    /// Whether a device backup leaves out A's record or the folder of its store.
    private func excludedFromBackup() throws -> [String: Bool?] {
        let store = MiniAppIdentity(appA)!.storeID.uuidString.lowercased()
        return try [
            "records": URL.applicationSupportDirectory.appending(path: "Moonpool/portal-registrations.json"),
            "storeFolder": .libraryDirectory.appending(path: "WebKit/\(Bundle.main.bundleIdentifier!)/WebsiteDataStore/\(store)"),
        ].mapValues { try $0.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup }
    }

    // MARK: IL13

    private func tasks() async throws {
        let size = 512 << 20
        try write(manifest(appBig), "big/moonpool.json")
        try write("<!doctype html><title>big</title>", "big/index.html")
        try write("small", "big/small.txt")
        // Sparse, so these cost no disk space. Nothing reads the second one to its end.
        for (name, bytes) in ["big.txt": size, "huge.txt": 16 << 30] {
            try write("", "big/\(name)")
            truncate(box.appending(path: "big/\(name)").path, off_t(bytes))
        }
        let root = box.appending(path: "big")
        report["tasks"] = [
            "direct": try await directTasks(root), "aborted": try await aborted(root, size),
            "closed": try await closed(root, size), "released": try await released(root, size),
        ]
        report["shared"] = ["flood": try await flood(root), "largeManifest": try await largeManifest()]
    }

    /// The exact calls a task gets when it stops, or its Portal closes, at a chosen moment.
    private func directTasks(_ root: URL) async throws -> [String: Any] {
        var handler: PortalSchemeHandler!
        let portal = try await web.open(MiniAppRegistration(id: appBig, packageRoot: root)) {
            handler = PortalSchemeHandler(loader: $0)
            return handler
        }
        let webView = portal.webView
        let origin = "moonpool://\(appBig)"
        func calls(_ task: ScriptedTask) async throws -> [String] {
            handler.webView(webView, start: task)
            // Long enough for several more chunks, had the task not ended.
            try await Task.sleep(for: .milliseconds(250))
            return task.calls
        }
        func stopping(at call: String) -> ScriptedTask {
            ScriptedTask("\(origin)/big.txt") { received, task in
                if received.hasPrefix(call) { handler.webView(webView, stop: task) }
            }
        }
        var results: [String: Any] = [
            "finished": try await calls(ScriptedTask("\(origin)/small.txt")),
            "head": try await calls(ScriptedTask("\(origin)/big.txt", method: "HEAD")),
            "stoppedInResponse": try await calls(stopping(at: "response")),
            "stoppedInData": try await calls(stopping(at: "data")),
        ]
        let early = ScriptedTask("\(origin)/big.txt")
        handler.webView(webView, start: early)
        handler.webView(webView, stop: early)
        try await Task.sleep(for: .milliseconds(250))
        results["stoppedBeforeResponse"] = early.calls

        // Huge files take every place, so more requests wait. The second of them is stopped.
        let huge = (0..<16).map { _ in ScriptedTask("\(origin)/huge.txt") }
        for task in huge { handler.webView(webView, start: task) }
        var finished: [Int] = []
        let small = (0..<3).map { number in
            ScriptedTask("\(origin)/small.txt") { received, _ in
                if received == "finish" { finished.append(number) }
            }
        }
        var dropped: ScriptedTask! = ScriptedTask("\(origin)/small.txt")
        for task in [small[0], dropped!, small[1], small[2]] { handler.webView(webView, start: task) }
        try await Task.sleep(for: .milliseconds(100))
        handler.webView(webView, stop: dropped)
        results["waiting"] = small.map(\.calls)
        results["stoppedWhileWaiting"] = dropped.calls
        weak let kept = dropped
        dropped = nil
        try await Task.sleep(for: .milliseconds(100))
        results["keptAfterStop"] = kept != nil
        // One free place serves the others one after another.
        handler.webView(webView, stop: huge[0])
        try await wait("the waiting requests") { finished.count == 3 }
        results["stillReading"] = huge.dropFirst().count { $0.calls.last == "data" }
        results["finishedInOrder"] = finished
        for task in huge.dropFirst() { handler.webView(webView, stop: task) }
        try await Task.sleep(for: .milliseconds(250))
        results["waited"] = small.map(\.calls)

        // The Portal closes while it answers 16 requests and one more waits.
        for _ in 0..<15 { handler.webView(webView, start: ScriptedTask("\(origin)/huge.txt")) }
        let closing = ScriptedTask("\(origin)/huge.txt") { received, _ in
            if received == "data" { portal.close() }
        }
        handler.webView(webView, start: closing)
        results["closedWhileWaiting"] = try await calls(ScriptedTask("\(origin)/small.txt"))
        results["closed"] = closing.calls
        results["startedAfterClose"] = try await calls(ScriptedTask("\(origin)/small.txt"))
        return results
    }

    private func ended(_ log: RequestLog, _ size: Int, page: Any) async throws -> [String: Any] {
        let path = box.appending(path: "big/big.txt").path
        let deadline = ContinuousClock.now + .seconds(2)
        while openDescriptors(path) > 0, ContinuousClock.now < deadline { try await Task.sleep(for: .milliseconds(20)) }
        let entry = log.entry(endingWith: "/big.txt")!
        return [
            "page": page, "ending": entry.ending ?? "none", "chunks": entry.chunks,
            "chunksInFile": size / max(entry.firstChunkBytes, 1), "callsAfterEnd": entry.callsAfterEnd,
            "openDescriptors": openDescriptors(path),
        ]
    }

    private nonisolated func openDescriptors(_ file: String) -> Int {
        (0..<getdtablesize()).count { descriptor in
            var path = [UInt8](repeating: 0, count: Int(MAXPATHLEN))
            return fcntl(descriptor, F_GETPATH, &path) == 0
                && String(decoding: path.prefix { $0 != 0 }, as: UTF8.self).hasSuffix(file)
        }
    }

    private func aborted(_ root: URL, _ size: Int) async throws -> [String: Any] {
        let opened = try await open(appBig, root)
        let page = try await ask(opened.portal.webView, """
            const controller = new AbortController();
            const response = await fetch('big.txt', { signal: controller.signal });
            const reader = response.body.getReader();
            await reader.read();
            controller.abort();
            try { while (!(await reader.read()).done); return 'read to the end'; } catch (error) { return error.name; }
            """)
        try await wait("WebKit to stop the task") { opened.log.entry(endingWith: "/big.txt")?.ending != nil }
        try await Task.sleep(for: .milliseconds(250))
        let result = try await ended(opened.log, size, page: page.value)
        dismiss(opened)
        return result
    }

    private func closed(_ root: URL, _ size: Int) async throws -> [String: Any] {
        // Its own scope, so that no local value keeps the Portal.
        func close() async throws -> (RequestLog, Watched, Answer) {
            let opened = try await open(appBig, root)
            async let page = ask(opened.portal.webView, """
                try { await (await fetch('big.txt')).arrayBuffer(); return 'read to the end'; } catch (error) { return error.name; }
                """)
            try await wait("the first chunk") { (opened.log.entry(endingWith: "/big.txt")?.chunks ?? 0) > 0 }
            dismiss(opened)
            return (opened.log, Watched(opened.portal), try await page)
        }
        let (log, watched, page) = try await close()
        try? await wait("release", seconds: 5) { watched.isReleased }
        var result = try await ended(log, size, page: page.value)
        result["deallocated"] = watched.report
        return result
    }

    private func released(_ root: URL, _ size: Int) async throws -> [String: Any] {
        func release() async throws -> (RequestLog, Watched) {
            let opened = try await open(appBig, root)
            // More than 16, so that some of them wait.
            _ = try await opened.portal.webView.evaluateJavaScript("""
                const read = async (path) => (await fetch(path)).arrayBuffer();
                read('big.txt');
                for (let index = 1; index < 20; index += 1) read('big.txt?' + index);
                0
                """)
            try await wait("the first chunk of 20 requests") {
                opened.log.unfinished == 20 && (opened.log.entry(endingWith: "/big.txt")?.chunks ?? 0) > 0
            }
            opened.portal.webView.removeFromSuperview()
            return (opened.log, Watched(opened.portal))
        }
        let (log, watched) = try await release()
        try? await wait("release", seconds: 5) { watched.webView == nil }
        let calls = log.calls
        try? await wait("release", seconds: 5) { watched.isReleased }
        try await Task.sleep(for: .milliseconds(250))
        var result = try await ended(log, size, page: NSNull())
        // WebKit may drop the tasks without a stop, so count from the WebView's release.
        result["callsAfterEnd"] = log.calls - calls
        result["unfinished"] = log.unfinished
        result["deallocated"] = watched.report
        return result
    }

    // MARK: IL14

    /// A page asks for one file a thousand times at once. Meanwhile another app is opened.
    private func flood(_ root: URL) async throws -> [String: Any] {
        try write(String(repeating: "x", count: 300 << 10), "big/flood.txt")
        try write(manifest("com.example.loader.during"), "during/moonpool.json")
        try write("<!doctype html><title>during</title>", "during/index.html")
        let opened = try await open(appBig, root)
        let path = box.appending(path: "big/flood.txt").path
        let running = OSAllocatedUnfairLock(initialState: true)
        let sampler = Task.detached { [self] in
            var most = 0
            while running.withLock({ $0 }) { most = max(most, openDescriptors(path)) }
            return most
        }
        async let page = ask(opened.portal.webView, """
            const read = async (index) => {
                const response = await fetch('flood.txt?' + index);
                return response.status + ' ' + (await response.arrayBuffer()).byteLength;
            };
            const answers = await Promise.all(Array.from({ length: 1000 }, (_, index) => read(index).catch((error) => error.name)));
            const counts = {};
            for (const answer of answers) counts[answer] = (counts[answer] ?? 0) + 1;
            return counts;
            """)
        try await wait("the flood") { opened.log.unfinished > 100 }
        let unfinished = opened.log.unfinished
        let other = try await web.open(
            MiniAppRegistration(id: "com.example.loader.during", packageRoot: box.appending(path: "during")))
        let unfinishedAfterwards = opened.log.unfinished
        let answers = try await page.value
        running.withLock { $0 = false }
        let result: [String: Any] = [
            "answers": answers, "mostUnfinished": opened.log.mostUnfinished, "mostOpenFiles": await sampler.value,
            "otherApp": other.created ? "created" : "verified",
            "unfinishedAtOpening": unfinished, "unfinishedAfterOpening": unfinishedAfterwards,
        ]
        other.close()
        dismiss(opened)
        return result
    }

    /// Opens a package whose manifest takes long to read, and measures how long that holds up the main actor.
    private func largeManifest() async throws -> [String: Any] {
        try write(String(repeating: " ", count: 16 << 20) + manifest("com.example.other"), "large/moonpool.json")
        var longest = Duration.zero
        let ticks = Task {
            var last = ContinuousClock.now
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(1))
                longest = max(longest, .now - last)
                last = .now
            }
        }
        try await Task.sleep(for: .milliseconds(20))
        let start = ContinuousClock.now
        var outcome = "opened"
        do {
            _ = try await web.open(MiniAppRegistration(id: "com.example.loader.large", packageRoot: box.appending(path: "large")))
        } catch { outcome = String(describing: error) }
        let total = ContinuousClock.now - start
        try await Task.sleep(for: .milliseconds(20))
        ticks.cancel()
        return ["outcome": outcome, "milliseconds": Int(total / .milliseconds(1)), "longestPause": Int(longest / .milliseconds(1))]
    }

    /// Weak references to the parts of one Portal, to see that they are released.
    @MainActor
    private final class Watched {
        weak var portal: Portal?
        weak var webView: WKWebView?
        weak var handler: AnyObject?

        init(_ portal: Portal) {
            self.portal = portal
            webView = portal.webView
            handler = portal.webView.configuration.urlSchemeHandler(forURLScheme: "moonpool") as AnyObject?
        }

        var isReleased: Bool { portal == nil && webView == nil && handler == nil }
        var report: [String: Bool] { ["portal": portal == nil, "webView": webView == nil, "handler": handler == nil] }
    }

    private func redacted(_ text: String) -> String {
        text.replacingOccurrences(of: NSHomeDirectory(), with: "~")
    }
}
