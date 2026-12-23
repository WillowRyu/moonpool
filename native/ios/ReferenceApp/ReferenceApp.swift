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
        guard let run = argument("--run"), run == "first" || run == "repeat" else { preconditionFailure("unknown run") }
        let stage = StageController()
        window = stage.window(in: scene)
        let device = deviceDescription()
        let thread = Thread {
            Scenario(run: run, device: device, show: { text in
                Task { @MainActor in stage.show(text) }
            }).execute()
        }
        thread.name = "MoonpoolT37Driver"
        thread.start()
    }
}
