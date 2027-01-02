import Foundation
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb

/// Page code: the document's client, and a call whose error is a value too.
let client = """
    const client = await window.moonpool.connect();
    const attempt = (method, params) => client.call(method, params).then((value) => ({ value }),
      ({ name, code, message, data }) => ({ name, code, message, data }));
    """

/// The capabilities of one host.
struct Providers {
    var profile: (any ProfileProvider)?
    var storage: (any StorageProvider)?
}

/// Whole bridged Portals: the shared client in a real page, the channel, and a real
/// private host runtime each. The scenarios that share them open them here and look
/// into them.
@MainActor
class PortalScenarios {
    @MainActor
    final class Opened {
        let bridged: BridgedPortal
        let page: Page

        init(_ bridged: BridgedPortal) {
            self.bridged = bridged
            page = Page(bridged.portal)
        }

        func close() {
            bridged.close()
            bridged.portal.removeFromSuperview()
        }
    }

    let stage: StageController
    let engine: MoonpoolHostEngine
    let host: HostConfiguration
    private let records = FileRegistrationStore()
    private let stores = WebKitStores()
    private(set) var endings: [Section] = []
    private(set) lazy var registry = PortalRegistry(records: records, stores: stores)
    private(set) lazy var web = PortalWeb(registry: registry, onRetire: { [unowned self] in ended($0, $1) })
    private(set) lazy var portals = BridgedPortals(engine: engine, web: web, storage: nil)

    func ended(_ portal: Portal, _ refusal: Refusal) {
        endings.append(["app": portal.identity.id, "refusal": "\(refusal)", "active": portal.isActive])
    }

    /// `host` is the one that Portals get unless a scenario names another.
    init(stage: StageController, engine: MoonpoolHostEngine, host: HostConfiguration) {
        self.stage = stage
        self.engine = engine
        self.host = host
    }

    /// Shows a Portal of `app`. The default handler puts the test script in front of the library's own.
    func open(
        _ app: String, _ host: HostConfiguration? = nil, providers: Providers = Providers(),
        handler: (PackageLoader) -> PortalSchemeHandler = { hooked($0) }
    ) async throws -> Opened {
        let portals = BridgedPortals(engine: engine, web: web, storage: providers.storage)
        return show(try await portals.open(
            registration(app), for: .noAccounts, host ?? self.host, profile: providers.profile, handler: handler
        ))
    }

    func show(_ bridged: BridgedPortal) -> Opened {
        stage.add(bridged.portal)
        return Opened(bridged)
    }

    /// Opens `app` and waits for its first document.
    func connected(
        _ app: String, _ host: HostConfiguration? = nil, providers: Providers = Providers()
    ) async throws -> Opened {
        let opened = try await open(app, host, providers: providers)
        try await opened.page.next()
        return opened
    }

    /// The library keeps these to itself. Only a test has to look at a runtime or end it.
    func channel(of portal: Portal) -> GuestChannel {
        Mirror(reflecting: portal).descendant("page", "some", "bridge", "some") as! GuestChannel
    }

    func runtime(of channel: GuestChannel) -> PortalHostRuntime {
        Mirror(reflecting: channel).descendant("host", "runtime") as! PortalHostRuntime
    }

    func runtime(of bridged: BridgedPortal) -> PortalHostRuntime {
        Mirror(reflecting: bridged).descendant("host", "runtime") as! PortalHostRuntime
    }

    /// What the library counted, and what the kernel's context itself says: null once it has ended.
    func observe(_ bridged: BridgedPortal) async throws -> Section {
        let runtime = runtime(of: bridged)
        let state = await withCheckedContinuation { continuation in
            runtime.readState { continuation.resume(returning: $0) }
        }
        // Host texts take another way than this answer, so the last of them may still be coming.
        try await settle()
        let seen = bridged.observations()
        return [
            "runtimeId": seen.runtimeId, "phase": seen.phase.rawValue,
            "context": try state.map { try JSONSerialization.jsonObject(with: Data($0.utf8)) } ?? NSNull(),
            "runtime": [
                "staleGuestTexts": seen.runtime.staleGuestTexts, "guestTextsWithoutRoom": seen.runtime.guestTextsWithoutRoom,
                "tooLongGuestTexts": seen.runtime.tooLongGuestTexts, "staleHostTexts": seen.runtime.staleHostTexts,
                "receiveEvaluations": seen.runtime.receiveEvaluations, "hostTexts": seen.runtime.hostTexts,
                "providerCalls": seen.runtime.providerCalls, "staleProviderCalls": seen.runtime.staleProviderCalls,
                "failedProviderCalls": seen.runtime.failedProviderCalls, "staleProviderAnswers": seen.runtime.staleProviderAnswers,
            ],
            "channel": Dictionary(uniqueKeysWithValues: seen.channel.map { ($0.key.rawValue, $0.value) }),
        ]
    }

    /// Whether an opening of `app` is refused, how many scheme handlers it made, and what is bound for the app.
    func refusal(_ app: String) async throws -> Section {
        func state() async throws -> Section {
            let listed = try await stores.identifiers()
            return ["record": try records.bindings().contains { $0.id == app },
                    "store": listed.contains(MiniAppIdentity(app)!.storeID)]
        }
        let before = try await state()
        var outcome = "opened"
        var handlers = 0
        do {
            try await portals.open(registration(app), for: .noAccounts, host) { loader in
                handlers += 1
                return PortalSchemeHandler(loader: loader)
            }.close()
        } catch {
            outcome = "\(error)"
        }
        return ["outcome": outcome, "handlers": handlers, "before": before, "after": try await state()]
    }
}

extension HostConfiguration {
    /// The host of T43.
    static func bridge(granting scopes: [String]) -> HostConfiguration {
        HostConfiguration(
            hostName: "Moonpool bridge", hostVersion: "0.4.0", grantedScopes: scopes, locale: "ko-KR", colorScheme: .light
        )
    }
}

/// A host as the shared vectors describe one.
struct DescribedHost: Decodable {
    struct HostInfo: Decodable { let name: String, version: String }
    struct Environment: Decodable { let locale: String, colorScheme: String }
    let hostInfo: HostInfo
    let environment: Environment

    func granting(_ scopes: [String]) -> HostConfiguration {
        HostConfiguration(
            hostName: hostInfo.name, hostVersion: hostInfo.version, grantedScopes: scopes,
            locale: environment.locale, colorScheme: ColorScheme(rawValue: environment.colorScheme)!
        )
    }
}
