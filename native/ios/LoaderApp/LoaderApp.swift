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
        let stage = StageController()
        window = stage.window(in: scene)
        let scenario = LoaderScenario(run: run, guarded: guarded, control: control, images: images, stage: stage)
        Task { await scenario.execute() }
    }
}
