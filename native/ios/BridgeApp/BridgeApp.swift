import MoonpoolGuestBridge
import MoonpoolHostRuntime
import UIKit

/// T41 bridge app. `run_t41.py` launches it with `--run first|repeat`; it opens
/// Portals with and without a real kernel behind them and writes
/// `Documents/t41-report.json`. Nothing here reaches the network.
@main
@MainActor
final class BridgeApp: UIResponder, UIApplicationDelegate {}

/// The app's one window scene. Its name is fixed for the Info.plist entry.
@objc(MoonpoolBridgeSceneDelegate)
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
        Task { await execute(run, on: stage) }
    }
}

/// Runs every stage, also after one that failed. The report is written after each
/// of them, so a run that hangs leaves what it has.
@MainActor
private func execute(_ run: String, on stage: StageController) async {
    var report: Section = ["run": run, "device": deviceDescription()]
    var seconds: [String: Double] = [:]
    var failures: [String: String] = [:]
    for (name, body) in stages(on: stage) {
        stage.show("T41 / \(run) / \(name)")
        let start = ContinuousClock.now
        do { report[name] = try await within(20, body) } catch { failures[name] = String(describing: error) }
        seconds[name] = (ContinuousClock.now - start) / .seconds(1)
        if !failures.isEmpty { report["error"] = failures }
        report["seconds"] = seconds
        write(report)
    }
    report["complete"] = true
    write(report)
    stage.show("T41 / \(run) / \(failures.isEmpty ? "complete" : "failed: \(failures.keys.sorted())")")
}

private func write(_ report: Section) {
    // Every stage returns JSON values only, and the app's own folder can be written.
    let data = try! JSONSerialization.data(withJSONObject: report, options: [.sortedKeys, .withoutEscapingSlashes])
    try! data.write(to: .documentsDirectory.appending(path: "t41-report.json"), options: .atomic)
}

@MainActor
private func stages(on stage: StageController) -> [(String, @MainActor () async throws -> Section)] {
    guard case let .connected(engine) = MoonpoolHostEngine.connect(), let script = GuestScripts.load() else {
        preconditionFailure("no host engine, or the packaged guest script is not the build's")
    }
    let channel = ChannelScenarios(stage: stage, startScript: script)
    let kernel = KernelScenarios(stage: stage, engine: engine)
    return [
        ("refusals", kernel.refusals), ("page", kernel.page), ("strangers", channel.strangers),
        ("exact", channel.exact), ("vectors", kernel.vectors), ("order", kernel.order), ("sender", channel.sender),
        ("frames", channel.frames), ("documents", kernel.documents), ("unpackaged", channel.unpackaged),
        ("outside", kernel.outside), ("late", channel.late), ("emitted", kernel.emitted),
        ("several", kernel.several), ("closed", channel.closed), ("ending", channel.ending),
        ("leftovers", kernel.leftovers), ("hostEnded", channel.hostEnded), ("restored", channel.restored),
        ("swapped", channel.swapped), ("released", channel.released), ("notifications", kernel.notifications),
        // The last one closes the engine.
        ("runtimeLoss", kernel.runtimeLoss),
    ]
}
