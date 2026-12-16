import UIKit

/// T37 reference app. `run_t37.py` launches it with `--run first|repeat`; a
/// driver thread runs the scenarios and writes `Documents/t37-report.json`.
@main
@MainActor
final class ReferenceApp: UIResponder, UIApplicationDelegate {}

/// The app's one window scene. Its name is fixed for the Info.plist entry.
@objc(MoonpoolSceneDelegate)
@MainActor
final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(
        _ scene: UIScene,
        willConnectTo session: UISceneSession,
        options connectionOptions: UIScene.ConnectionOptions
    ) {
        guard let scene = scene as? UIWindowScene else { return }
        let arguments = ProcessInfo.processInfo.arguments
        let requested = arguments.firstIndex(of: "--run").flatMap { index in
            arguments.indices.contains(index + 1) ? arguments[index + 1] : nil
        }
        guard let run = requested, run == "first" || run == "repeat" else {
            preconditionFailure("unknown run")
        }
        let controller = StatusController()
        let window = UIWindow(windowScene: scene)
        window.rootViewController = controller
        self.window = window
        window.makeKeyAndVisible()
        controller.show("T37 / \(run) / starting")

        let environment = ProcessInfo.processInfo.environment
        let device = DeviceDescription(
            os: UIDevice.current.systemVersion,
            model: environment["SIMULATOR_MODEL_IDENTIFIER"] ?? "device",
            deviceName: environment["SIMULATOR_DEVICE_NAME"] ?? "device"
        )
        let thread = Thread {
            Scenario(run: run, device: device, show: { text in
                Task { @MainActor in controller.show(text) }
            }).execute()
        }
        thread.name = "MoonpoolT37Driver"
        thread.start()
    }
}

@MainActor
final class StatusController: UIViewController {
    private let status = UILabel()

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        status.translatesAutoresizingMaskIntoConstraints = false
        status.numberOfLines = 0
        status.font = .systemFont(ofSize: 19)
        view.addSubview(status)
        NSLayoutConstraint.activate([
            status.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            status.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),
            status.centerYAnchor.constraint(equalTo: view.centerYAnchor),
        ])
    }

    func show(_ text: String) {
        loadViewIfNeeded()
        status.text = text
    }
}

struct DeviceDescription: Sendable {
    let os: String
    let model: String
    let deviceName: String
}
