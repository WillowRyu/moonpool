import Foundation
import MoonpoolHostRuntime
import MoonpoolNativeHTTP
import MoonpoolPortalWeb

public enum ColorScheme: String, Sendable {
    case light, dark
}

/// What the trusted host grants a mini app and tells it about itself (SPEC §5).
/// The mini app can read all of it, so it never holds a credential.
public struct HostConfiguration: Sendable {
    public let hostName: String
    public let hostVersion: String
    public let grantedScopes: [String]
    public let locale: String
    public let colorScheme: ColorScheme

    public init(hostName: String, hostVersion: String, grantedScopes: [String], locale: String, colorScheme: ColorScheme) {
        self.hostName = hostName
        self.hostVersion = hostVersion
        self.grantedScopes = grantedScopes
        self.locale = locale
        self.colorScheme = colorScheme
    }
}

/// SPEC §6.2: a mini app asks for the Portal that shows it to be dismissed.
///
/// Take the Portal off the screen, now or after an animation, and call its `close()`, which
/// ends that Portal and no other however late it comes. The mini app has its answer already.
/// The text is the mini app's reason, or nil: it can be very long and say anything, so
/// shorten it before it is shown or passed on. Called once for each request, and a page can
/// ask again until its Portal ends.
public typealias CloseRequestHandler = @MainActor (Portal, String?) -> Void

/// Opens Portals whose guests can reach the host: each has its own private host
/// runtime and authenticated guest channel. An app with the scopes `http` and
/// `cookies` has one native session with its registered services, whichever Portal
/// asks (SPEC §6.5).
@MainActor
public final class BridgedPortals {
    private let engine: MoonpoolHostEngine
    private let web: PortalWeb
    private let service: (InspectedPackage) -> HostService?

    /// - Parameter service: what answers an app's `http.*` and `cookies.*`. A test may give
    ///   another, or none.
    public init(
        engine: MoonpoolHostEngine, web: PortalWeb,
        service: @escaping (InspectedPackage) -> HostService? = { app in
            NativeServices(session: NativeSessions.shared.of(app.identity.id), origins: app.services).start
        }
    ) {
        self.engine = engine
        self.web = web
        self.service = service
    }

    /// Inspects the package and starts the Portal's host runtime, so that a guest loads
    /// only once its host is ready. The shared kernel checks the whole manifest on the
    /// way (SPEC §7). Then it opens the app as `PortalWeb.open` does. A refusal also ends
    /// the runtime.
    ///
    /// `providers` are the capabilities this Portal's host has. The scopes of
    /// `configuration` say what the mini app may use of them. `onCloseRequested` dismisses
    /// the Portal when the mini app asks, and without it `portal.close` is unavailable. The
    /// Portal keeps it, so it must not hold the Portal or what owns it.
    public func open(
        _ registration: MiniAppRegistration, _ configuration: HostConfiguration,
        providers: HostProviders = HostProviders(),
        handler: (PackageLoader) -> PortalSchemeHandler = { PortalSchemeHandler(loader: $0) },
        onCloseRequested: CloseRequestHandler? = nil
    ) async throws(Refusal) -> BridgedPortal {
        guard let script = GuestScripts.load() else { throw .bridgeUnsupported }
        let app = try await web.inspect(registration)
        let host = RuntimeHost(
            app.identity.id, config: Self.kernelConfig(app, configuration), providers: providers, service: service(app),
            onCloseRequested: onCloseRequested
        )
        if let refusal = await host.start(engine) { throw refusal }
        let channel = GuestChannel(host: host, startScript: script)
        host.channel = channel
        do throws(Refusal) {
            let portal = try await web.open(app, bridge: channel, handler: handler)
            host.portal = portal
            // Its end may have come before there was a Portal to tell.
            guard !host.hasEnded else { throw .hostRuntimeFailed }
            return BridgedPortal(portal, host, channel)
        } catch {
            host.portal?.close()
            host.retire()
            throw error
        }
    }

    /// The manifest has been parsed as one JSON value, so its text goes in unchanged.
    private static func kernelConfig(_ app: InspectedPackage, _ host: HostConfiguration) -> String {
        let hostInfo = object(["name": json(host.hostName), "version": json(host.hostVersion), "platform": json("ios")])
        return object(["manifest": app.manifest, "hostInfo": hostInfo, "grantedScopes": json(host.grantedScopes),
                       "environment": environment(host.locale, host.colorScheme)])
    }
}

/// SPEC §6.4: the environment, or what changed in it. Absent members are left out.
private func environment(_ locale: String?, _ colorScheme: ColorScheme?) -> String {
    object(["locale": locale.map(json), "colorScheme": (colorScheme?.rawValue).map(json)])
}

/// JSON text of an object with these members in this order, which `JSONEncoder` does not promise.
private func object(_ members: KeyValuePairs<String, String?>) -> String {
    "{" + members.compactMap { name, value in value.map { "\"\(name)\":\($0)" } }.joined(separator: ",") + "}"
}

private func json(_ value: some Encodable) -> String {
    // Encoding fails only for numbers that JSON lacks, and these values have none.
    String(decoding: try! JSONEncoder().encode(value), as: UTF8.self)
}

/// One Portal with its private host runtime and its guest channel (ADR 0025).
/// Show `portal` like any other view. Releasing both ends them too.
@MainActor
public final class BridgedPortal {
    /// For verification: the runtime and what became of each message. Counts, never text.
    public struct Observations: Sendable {
        public let runtimeId: Int
        public let phase: PortalHostRuntime.Phase
        public let runtime: PortalHostRuntime.Counters
        public let channel: [GuestChannel.Outcome: Int]

        /// Requests to close whose document had ended before the main thread got to them.
        public let lateCloseRequests: Int
    }

    public let portal: Portal
    private let host: RuntimeHost
    private let channel: GuestChannel

    fileprivate init(_ portal: Portal, _ host: RuntimeHost, _ channel: GuestChannel) {
        self.portal = portal
        self.host = host
        self.channel = channel
    }

    /// SPEC §6.4: tells the current document that its Portal is shown or hidden, if it has initialized.
    public func notifyLifecycle(_ state: LifecycleState) {
        guard let generation = channel.generation else { return }
        host.runtime.notifyLifecycle(documentGeneration: generation, state: state)
    }

    /// SPEC §6.4: what changed since `BridgedPortals.open` was told. The current
    /// document hears of it if it has initialized, and every later one starts with it.
    public func notifyEnvironment(locale: String? = nil, colorScheme: ColorScheme? = nil) {
        // The runtime was configured before this Portal opened, so this cannot throw.
        try? host.runtime.notifyEnvironment(changes: environment(locale, colorScheme))
    }

    public func observations() -> Observations {
        let runtime = host.runtime!
        return Observations(
            runtimeId: runtime.runtimeId, phase: runtime.phase, runtime: runtime.counters, channel: channel.counts,
            lateCloseRequests: host.lateCloseRequests
        )
    }

    /// Ends the Portal and its host runtime, and keeps the app's store.
    public func close() { portal.close() }
}

/// One private host runtime as one channel uses it. The runtime reports on its own
/// queue, so everything here is handed over to the main thread and nothing waits.
@MainActor
private final class RuntimeHost: GuestHost, PortalHostListener {
    private let miniAppId: String
    private let config: String
    private let providers: HostProviders
    private let service: HostService?
    private let onCloseRequested: CloseRequestHandler?
    private var starting: CheckedContinuation<Refusal?, Never>?

    /// Nil only until `start`.
    private(set) var runtime: PortalHostRuntime!
    private(set) var hasEnded = false
    private(set) var lateCloseRequests = 0
    weak var channel: GuestChannel?
    weak var portal: Portal?

    init(
        _ miniAppId: String, config: String, providers: HostProviders, service: HostService?,
        onCloseRequested: CloseRequestHandler?
    ) {
        self.miniAppId = miniAppId
        self.config = config
        self.providers = providers
        self.service = service
        self.onCloseRequested = onCloseRequested
    }

    /// Returns why the runtime did not take its configuration, or nil if it did. Called once.
    func start(_ engine: MoonpoolHostEngine) async -> Refusal? {
        await withCheckedContinuation { continuation in
            starting = continuation
            do {
                runtime = try engine.createPortalRuntime(listener: self)
            } catch {
                answer(.hostRuntimeFailed)
            }
        }
    }

    private func answer(_ refusal: Refusal?) {
        starting?.resume(returning: refusal)
        starting = nil
    }

    func admitDocument() -> String? { runtime.admitDocument() }

    func endDocument() { runtime.endDocument() }

    func deliver(_ text: NSString, from documentGeneration: String) {
        _ = runtime.deliverVerifiedGuestText(documentGeneration: documentGeneration, text: text)
    }

    func retire() { runtime.retire() }

    /// Keeps the order of the runtime's reports, which separate tasks would not.
    private nonisolated func onMain(_ work: @escaping @MainActor @Sendable (RuntimeHost) -> Void) {
        DispatchQueue.main.async { MainActor.assumeIsolated { work(self) } }
    }

    nonisolated func portalHostRuntime(_ runtime: PortalHostRuntime, didLoad loadCheck: String) {
        // Throws only if the runtime has retired meanwhile, which `didRetire` reports.
        try? runtime.configure(
            config: config, miniAppId: miniAppId, providers: providers, service: service, dismisses: onCloseRequested != nil
        )
    }

    nonisolated func portalHostRuntimeDidConfigure(_ runtime: PortalHostRuntime) {
        onMain { $0.answer(nil) }
    }

    nonisolated func portalHostRuntime(
        _ runtime: PortalHostRuntime, didEmit text: String, to documentGeneration: String
    ) {
        onMain { $0.channel?.send(text, to: documentGeneration) }
    }

    /// The answer is on its way to the main thread already, so the guest gets it first.
    nonisolated func portalHostRuntime(
        _ runtime: PortalHostRuntime, didRequestClose reason: String?, from documentGeneration: String
    ) {
        onMain { $0.closeRequested(reason, by: documentGeneration) }
    }

    /// SPEC §5.2: a document that has ended starts nothing. Its Portal, or the next document, goes on.
    private func closeRequested(_ reason: String?, by documentGeneration: String) {
        channel?.afterTexts(for: documentGeneration) { [weak self] isCurrent in
            guard let self else { return }
            guard isCurrent, let portal else { return lateCloseRequests += 1 }
            onCloseRequested?(portal, reason)
        }
    }

    nonisolated func portalHostRuntime(_ runtime: PortalHostRuntime, didRetire cause: PortalHostRuntime.RetireCause) {
        onMain {
            $0.hasEnded = true
            $0.answer(cause == .manifestInvalid ? .manifestInvalid : .hostRuntimeFailed)
            // Nothing happens if the Portal ended first and retired its runtime.
            $0.portal?.fail(.hostRuntimeFailed)
        }
    }
}
