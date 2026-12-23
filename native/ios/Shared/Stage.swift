import UIKit

/// Shows the running stage above the Portals, which must be on screen: WebKit
/// slows the timers of a page that is not. T39 and T41 share it.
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

    /// Fills the window of a new scene.
    func window(in scene: UIWindowScene) -> UIWindow {
        let window = UIWindow(windowScene: scene)
        window.rootViewController = self
        window.makeKeyAndVisible()
        return window
    }
}

/// What the run script launched the app with.
func argument(_ name: String) -> String? {
    let arguments = ProcessInfo.processInfo.arguments
    guard let index = arguments.firstIndex(of: name), arguments.indices.contains(index + 1) else { return nil }
    return arguments[index + 1]
}

@MainActor
func deviceDescription() -> [String: String] {
    let environment = ProcessInfo.processInfo.environment
    return [
        "os": UIDevice.current.systemVersion,
        "model": environment["SIMULATOR_MODEL_IDENTIFIER"] ?? "device",
        "name": environment["SIMULATOR_DEVICE_NAME"] ?? "device",
    ]
}
