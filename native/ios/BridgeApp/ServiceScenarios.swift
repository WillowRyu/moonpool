import Foundation
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolNativeHTTP
import MoonpoolPortalWeb

private let appA = "com.example.service.a"
private let appB = "com.example.service.b"
private let shopApp = "com.example.service.shop"

private let initialize = "\(client) return client.initialize();"

/// T43: mini apps in real pages reach a service through the native client, with the cookies
/// of their app. The service is t43_services.py on the development machine.
@MainActor
final class ServiceScenarios: PortalScenarios, ServiceBench {
    private let file: Section

    /// The origins of this run, by their names in the cases.
    private let places: [String: String]
    private let clients: HostClients
    private var opened: [String: Opened] = [:]

    /// Where the Portals whose first reset fails keep their cookies.
    private let failing = URL.cachesDirectory.appending(path: "failing")
    private var resets = 0
    private lazy var otherPortals = [
        "none": BridgedPortals(engine: engine, web: web, storage: nil) { _, _ in nil },
        "clear fails": BridgedPortals(
            engine: engine, web: PortalWeb(registry: PortalRegistry(sessions: NativeSessions(directory: failing))), storage: nil),
    ]

    init(stage: StageController, engine: MoonpoolHostEngine, file: Section) {
        self.file = file
        places = file["places"] as! [String: String]
        clients = HostClients(stage: stage, places: places)
        chmod(failing.path, 0o700)
        try? FileManager.default.removeItem(at: failing)
        super.init(stage: stage, engine: engine, host: .bridge(granting: ["http", "cookies"]))
    }

    /// C10: the host app signs in to the same service in its own ways, and still is when all the others are done.
    func hostBefore() async throws -> Section { try await clients.signIn() }

    func hostAfter() async throws -> Section { try await clients.signedIn([appA, appB, shopApp]) }

    /// C04: the cases of the cookie profile, on the library's jar alone.
    func cookies() async throws -> Section {
        let list = Bundle.main.bundleURL.appending(path: "MoonpoolNativeHTTP_MoonpoolNativeHTTP.bundle/moonpool/public_suffix_list.dat")
        return ["cases": CookieReplay.run(file["cookies"] as! [Section], PublicSuffixList(try Data(contentsOf: list))!)]
    }

    /// C05: which services can be registered.
    func registrations() async throws -> Section {
        var refusals: [Any] = []
        for tried in file["registrations"] as! [Section] {
            let services = (tried["services"] as! [String]).map(places.fill)
            do {
                _ = try await web.inspect(registration(appA, services: services))
                refusals.append(NSNull())
            } catch {
                refusals.append("\(error)")
            }
        }
        return ["refusals": refusals]
    }

    /// C01: the first request of the process has to wait until the Public Suffix List is read. Its
    /// document ends meanwhile, so the service must not hear of it. No request may come before this one.
    func firstRequest() async throws -> Section {
        let session = NativeSessions(directory: .cachesDirectory.appending(path: "first request")).of(appA)
        await session.load()
        let services = NativeServices(session: session, origins: ServiceOrigins([places["main"]!])!)
        let request = #"{"url": "\#(places["main"]!)/?case=C01-first&step=ended", "method": "POST", "headers": {}, "credentials": "include"}"#
        let end = ContinuousClock.now + .milliseconds(2)
        return ["outcome": await withCheckedContinuation { continuation in
            services.take("http.request", request, body: nil, isCurrent: { ContinuousClock.now < end }) {
                continuation.resume(returning: $0?.first ?? "none")
            }?.begin {}
        }]
    }

    /// C01–C08, C11: the shared cases and those of iOS.
    func cases() async throws -> Section { try await ServiceCases(file, places: places, bench: self).run() }

    func open(_ name: String, _ described: Section) async throws {
        let app = registration(described["app"] as! String, services: described["services"] as! [String])
        let portals = (described["sessions"] as? String).map { otherPortals[$0]! } ?? portals
        let portal = show(try await portals.open(app, for: .noAccounts, .bridge(granting: described["scopes"] as! [String])) { hooked($0) })
        opened[name] = portal
        _ = try await portal.page.next().run(initialize)
    }

    func close(_ name: String) { opened.removeValue(forKey: name)!.close() }

    func reload(_ name: String) async throws {
        _ = try await opened[name]!.page.leave("location.reload()").run(initialize)
    }

    func call(_ name: String, _ method: String, _ parameters: Section) async throws -> CallOutcome {
        let page = opened[name]!.page
        if name == "A clear fails" {
            // Nothing in the directory can be deleted during the first reset. That has to be enough.
            let isFirstReset = method == "http.resetSession" && resets == 0
            if isFirstReset { resets += 1 }
            chmod(failing.path, isFirstReset ? 0o500 : 0o700)
        }
        let parameters = String(decoding: try JSONSerialization.data(withJSONObject: parameters), as: UTF8.self)
        // A long text is reported by its length and digest, and so is one that begins with a byte
        // order mark, because `JSONSerialization` would drop it.
        let call = try await page.start("""
            \(client)
            const outcome = await attempt('\(method)', \(parameters));
            const text = outcome.value?.bodyText ?? '';
            if (text.length <= 1000 && !text.startsWith('\\uFEFF')) return outcome;
            const bodyText = { length: text.length, sha256: await __t41.digest(text) };
            return { value: { ...outcome.value, bodyText } };
            """)
        return { try await page.outcome(call)?["value"] as? Section }
    }

    func control(_ path: String) async throws {
        let status = try await clients.request(places["control"]! + path)
        guard status == 200 else { throw ScenarioFailure(detail: "\(path) answers \(status)") }
    }

    /// C09, C12: an ordinary app in the web view that a host would give it.
    func shop() async throws -> Section {
        let main = places["main"]!
        let picture = RemoteImage(path: "picture.gif", target: "\(main)/picture.gif?case=C12-shop&step=picture", type: "image/gif")
        let app = registration(shopApp, images: RemoteImageRegistration(images: [picture]), services: [main])
        let portal = show(try await portals.open(app, for: .noAccounts, .bridge(granting: ["http", "cookies"])))
        _ = try await wait(for: "the script of the shop") {
            try? await portal.page.read("window.startShop ? (startShop('\(main)'), true) : null") as? Bool
        }
        let result = try await wait(for: "the result of the shop", seconds: 30) {
            try? await portal.page.read("window.t42page ?? null") as? Section
        }
        portal.close()
        return result
    }
}
