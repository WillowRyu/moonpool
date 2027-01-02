import UIKit

/// What lives as long as the process.
@main
final class CornerApp: UIResponder, UIApplicationDelegate {
    private(set) lazy var shop = Shop { [weak self] in self?.signOut() }
    private(set) lazy var miniApps = MiniApps()

    /// Because the user wants it, or because the login has ended by itself. Whoever comes next must find nothing of this one open,
    /// wherever it is.
    func signOut() {
        for place in miniApps.places { place.show(nil) }
        shop.signOut()
        for scene in UIApplication.shared.connectedScenes { (scene.delegate as? Window)?.startAgain() }
    }
}

/// The window, and which screen it shows.
final class Window: UIResponder, UIWindowSceneDelegate {
    private static let listIsOpen = "com.example.corner.list"

    var window: UIWindow?
    private let screens = UINavigationController()

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options: UIScene.ConnectionOptions) {
        guard let scene = scene as? UIWindowScene, let app = UIApplication.shared.delegate as? CornerApp else { return }
        screens.viewControllers = [HomeScreen(app)]
        // iOS has ended the app in the background, and the user comes back to where they were.
        if session.stateRestorationActivity?.activityType == Self.listIsOpen, app.shop.account != nil {
            screens.viewControllers.append(ListScreen(app))
        }
        window = UIWindow(windowScene: scene)
        window?.tintColor = .accent
        window?.rootViewController = screens
        window?.makeKeyAndVisible()
    }

    /// Back to the first screen, which shows who is there. iOS does this also while nobody looks.
    func startAgain() {
        if screens.presentedViewController != nil { screens.dismiss(animated: false) }
        screens.popToRootViewController(animated: false)
        (screens.topViewController as? HomeScreen)?.showAccount()
    }

    func stateRestorationActivity(for scene: UIScene) -> NSUserActivity? {
        screens.topViewController is ListScreen ? NSUserActivity(activityType: Self.listIsOpen) : nil
    }
}

extension UIColor {
    static let paper = either(0xF2EFE4, 0x101512)
    static let card = either(0xFFFDF8, 0x18201C)
    static let accent = either(0x1F6F54, 0x7FCBAB)

    private static func either(_ light: Int, _ dark: Int) -> UIColor {
        UIColor { traits in
            let color = traits.userInterfaceStyle == .dark ? dark : light
            return UIColor(
                red: CGFloat(color >> 16) / 255, green: CGFloat(color >> 8 & 255) / 255, blue: CGFloat(color & 255) / 255, alpha: 1)
        }
    }
}
