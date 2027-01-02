import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolPortalWeb
import SafariServices
import UIKit
import os

/// What the Moonpool libraries need once for each process, and what this app gives to its mini app.
@MainActor
final class MiniApps {
    private nonisolated static let log = Logger(subsystem: "com.example.corner", category: "mini-apps")

    /// What the shop tells everybody. A registered origin is open to the page with every path, so it is another one than that of `Shop`,
    /// where this app signs in.
    private static let service = "https://localhost:47444"

    private static let shoppingList = MiniAppRegistration(
        id: "com.example.shopping",
        packageRoot: Bundle.main.bundleURL.appending(path: "com.example.shopping"),
        images: RemoteImageRegistration(images: [
            RemoteImage(path: "today.png", target: service + "/images/today.png", type: "image/png"),
        ]),
        services: [service]
    )

    /// Every place that shows a mini app, or is about to. It keeps none of them.
    private let known = NSHashTable<MiniAppView>.weakObjects()
    var places: [MiniAppView] { known.allObjects }

    /// Nil if the scripts in this app are not those that the library was built with. Then no mini app opens.
    private var portals: BridgedPortals?
    private var last: Task<Result<BridgedPortal, Refusal>, Never>?

    init() {
        guard case .connected(let engine) = MoonpoolHostEngine.connect() else { return }
        let web = PortalWeb(
            links: { [weak self] portal, url in self?.openInBrowser(url, from: portal) ?? false },
            onRetire: { [weak self] portal, refusal in self?.places.first { $0.shows(portal) }?.ended(refusal) }
        )
        let storage = DeviceStorage { partition, error in
            Self.log.error("\(partition.miniAppId) could not store something: \(error)")
        }
        portals = BridgedPortals(engine: engine, web: web, storage: storage)
    }

    func add(_ place: MiniAppView) { known.add(place) }

    /// Opens the shopping list for `account`. Without `onDone` the mini app cannot ask to be closed. Whoever does not want the answer
    /// any more cancels the task.
    ///
    /// One after the other. An opening that is called off holds the mini app for its account until it has ended, and until then
    /// Moonpool refuses the next user.
    func open(for account: Account, _ screen: UITraitCollection, onDone: CloseRequestHandler?) -> Task<Result<BridgedPortal, Refusal>, Never> {
        let before = last
        let opening = Task { [portals] () -> Result<BridgedPortal, Refusal> in
            _ = await before?.value
            guard let portals else { return .failure(.hostRuntimeFailed) }
            let host = HostConfiguration(
                hostName: "Corner", hostVersion: Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "",
                grantedScopes: ["profile", "storage", "http"], locale: Locale.current.identifier(.bcp47), colorScheme: screen.colors
            )
            do throws(Refusal) {
                // The name and nothing else. What a mini app knows, it can send to anybody.
                let profile = Visitor(profile: Profile(displayName: account.name))
                return .success(try await portals.open(Self.shoppingList, for: account.key, host, profile: profile, onCloseRequested: onDone))
            } catch {
                return .failure(error)
            }
        }
        last = opening
        return opening
    }

    /// Deletes what the mini app has stored for `account`, and says whether everything is gone.
    func erase(_ account: Account) async -> Bool { await erase(.account(account.key)) }

    /// The same for everybody who uses this device, and then every place tries again. It is the way out if the store of the mini app is
    /// refused. To delete what one account has does not always help: the library may not know whose the store is.
    func startAnew() async {
        _ = await erase(.app(MiniAppIdentity(Self.shoppingList.id)!))
        for place in places { place.startAnew() }
    }

    private func erase(_ what: Erasing) async -> Bool {
        do throws(Refusal) {
            guard let portals else { return false }
            try await portals.erase(what)
            return true
        } catch {
            Self.log.error("not everything is erased: \(String(describing: error))")
            return false
        }
    }

    /// The mini app has chosen the address. `UIApplication.open` would start any app that has claimed it, so it is shown in Safari's
    /// own view. The page can have waited some seconds since the tap, so somebody has to be looking at it still. Returns whether it is
    /// shown. If not, Moonpool ends the Portal, because a page may only stay if its link has gone somewhere else (SPEC §9.2).
    private func openInBrowser(_ url: URL, from portal: Portal) -> Bool {
        guard let place = places.first(where: { $0.shows(portal) }), place.seen, let screen = place.screen,
              screen.presentedViewController == nil else { return false }
        screen.present(SFSafariViewController(url: url), animated: true)
        return true
    }
}

private struct Visitor: ProfileProvider {
    let profile: Profile

    func get() -> Task<Profile, any Error> { Task { [profile] in profile } }
}

extension Account {
    /// The library stores a digest of it only.
    fileprivate var key: HostAccount { HostAccount(id)! }
}

extension UITraitCollection {
    var colors: ColorScheme { userInterfaceStyle == .dark ? .dark : .light }
}
