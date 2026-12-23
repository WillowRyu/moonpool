import UIKit

/// T39 loader app. `run_t39.py` launches it with `--run first|repeat` and the
/// addresses of its fixture servers; it writes `Documents/t39-report.json`.
@main
@MainActor
final class LoaderApp: UIResponder, UIApplicationDelegate {}

/// The app's one window scene. Its name is fixed for the Info.plist entry.
@objc(MoonpoolLoaderSceneDelegate)
@MainActor
final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(
        _ scene: UIScene,
        willConnectTo session: UISceneSession,
        options connectionOptions: UIScene.ConnectionOptions
    ) {
        guard let scene = scene as? UIWindowScene else { return }
        guard let run = argument("--run"), run == "first" || run == "repeat",
              let guarded = argument("--guarded"), let control = argument("--control"),
              let images = argument("--images").flatMap(ImageFixture.init) else {
            preconditionFailure("unknown run or fixture")
        }
        let controller = StageController()
        let window = UIWindow(windowScene: scene)
        window.rootViewController = controller
        self.window = window
        window.makeKeyAndVisible()
        let scenario = LoaderScenario(run: run, guarded: guarded, control: control, images: images, stage: controller)
        Task { await scenario.execute() }
    }

    private func argument(_ name: String) -> String? {
        let arguments = ProcessInfo.processInfo.arguments
        guard let index = arguments.firstIndex(of: name), arguments.indices.contains(index + 1) else { return nil }
        return arguments[index + 1]
    }
}

/// Shows the running stage above the Portals, which must be on screen: WebKit
/// slows the timers of a page that is not.
@MainActor
final class StageController: UIViewController {
    private let status = UILabel()
    private let portals = UIStackView()

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        status.numberOfLines = 0
        portals.axis = .vertical
        portals.distribution = .fillEqually
        for part in [status, portals] {
            part.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(part)
        }
        NSLayoutConstraint.activate([
            status.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 8),
            status.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            portals.topAnchor.constraint(equalTo: status.bottomAnchor, constant: 8),
            portals.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            portals.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            portals.bottomAnchor.constraint(equalTo: view.bottomAnchor),
        ])
    }

    func show(_ text: String) {
        loadViewIfNeeded()
        status.text = text
    }

    func add(_ portal: UIView) {
        loadViewIfNeeded()
        portals.addArrangedSubview(portal)
    }
}
