import MoonpoolGuestBridge
import MoonpoolHostRuntime
import UIKit

/// The bridge app of T41, T43, T45, T47, T50 and T52. Their run scripts launch it with
/// `--task t41|t43|t43-services|t45|t47|t50|t52|t55` and `--run first|repeat`. It opens Portals with and
/// without a real kernel behind them and writes `Documents/<task>-report.json`. Only the
/// services reach a server, which is the fixture on the development machine.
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
        guard let task = argument("--task"), ["t41", "t43", "t43-services", "t45", "t47", "t50", "t52", "t55", "t55-load", "t55-cold", "t55-warm"].contains(task) else { preconditionFailure("unknown task") }
        let stage = StageController()
        window = stage.window(in: scene)
        Task { await execute(task, run, on: stage) }
    }
}

/// Runs every stage, also after one that failed. The report is written after each
/// of them, so a run that hangs leaves what it has.
@MainActor
private func execute(_ task: String, _ run: String, on stage: StageController) async {
    var report: Section = ["run": run, "device": deviceDescription()]
    var seconds: [String: Double] = [:]
    var failures: [String: String] = [:]
    for (name, body) in stages(of: task, on: stage) {
        stage.show("\(task) / \(run) / \(name)")
        let start = ContinuousClock.now
        do { report[name] = try await within(name == "deviceFeatures" ? 100 : 40, body) } catch { failures[name] = String(describing: error) }
        seconds[name] = (ContinuousClock.now - start) / .seconds(1)
        if !failures.isEmpty { report["error"] = failures }
        report["seconds"] = seconds
        write(report, of: task)
    }
    report["complete"] = true
    write(report, of: task)
    stage.show("\(task) / \(run) / \(failures.isEmpty ? "complete" : "failed: \(failures.keys.sorted())")")
}

private func write(_ report: Section, of task: String) {
    // Every stage returns JSON values only, and the app's own folder can be written.
    let data = try! JSONSerialization.data(withJSONObject: report, options: [.sortedKeys, .withoutEscapingSlashes])
    try! data.write(to: .documentsDirectory.appending(path: "\(task)-report.json"), options: .atomic)
}

@MainActor
private func stages(of task: String, on stage: StageController) -> [(String, @MainActor () async throws -> Section)] {
    guard case let .connected(engine) = MoonpoolHostEngine.connect(), let scripts = GuestScripts.load() else {
        preconditionFailure("no host engine, or the packaged guest script is not the build's")
    }
    if task == "t43-services" {
        // The run script has put the cases there, with the places of its service.
        let given = try! Data(contentsOf: .documentsDirectory.appending(path: "t43-services.json"))
        let file = try! JSONSerialization.jsonObject(with: given) as! Section
        let services = ServiceScenarios(stage: stage, engine: engine, file: file)
        return [
            ("hostBefore", services.hostBefore), ("cookies", services.cookies), ("registrations", services.registrations),
            ("firstRequest", services.firstRequest), ("shop", services.shop), ("cases", services.cases), ("hostAfter", services.hostAfter),
        ]
    }
    // The last stage of the others closes the engine.
    if task == "t43" {
        let providers = ProviderScenarios(stage: stage, engine: engine), limits = LimitScenarios(stage: stage, engine: engine)
        return [
            ("unanswered", providers.beginTimeout), ("manifests", providers.manifests), ("page", providers.page),
            ("vectors", providers.vectors), ("failures", providers.failures), ("documents", providers.documents),
            ("replaced", providers.replaced), ("underWay", providers.underWay), ("busy", providers.busy), ("values", providers.values),
            ("partitions", providers.partitions), ("order", providers.order), ("answers", providers.answers),
            ("lengths", limits.lengths), ("calls", limits.calls), ("units", limits.units), ("requests", limits.requests),
            ("timeout", providers.timeout),
            ("engineClosed", providers.engineClosed),
        ]
    }
    if task == "t45" {
        let navigation = NavigationScenarios(stage: stage, engine: engine)
        var stages: [(String, @MainActor () async throws -> Section)] = []
        for group in navigation.groups { stages.append((group, { try await navigation.each(group) })) }
        return stages + [
            ("links", navigation.links), ("taps", navigation.taps), ("afterwards", navigation.afterwards), ("scripted", navigation.scripted),
            ("unserved", navigation.unserved), ("byHost", navigation.byHost), ("closing", navigation.closing),
            ("stores", navigation.stores),
        ]
    }
    if task == "t55" {
        let pool = PoolScenarios(stage: stage, engine: engine)
        return [
            ("warmUp", pool.warmUp), ("order", pool.order), ("visible", pool.visible), ("told", pool.told), ("between", pool.between),
            ("number", pool.number), ("warnings", pool.warnings), ("letGo", pool.letGo), ("compiler", compiler),
        ]
    }
    if task == "t55-load" {
        let load = LoadScenarios(stage: stage, engine: engine, service: argument("--service")!)
        if let kind = argument("--kind") { return load.kinds.filter { $0.0 == kind } }
        return [
            ("longest", load.longest), ("flood", load.flood), ("away", load.away), ("answers", load.answers),
            ("unread", load.unread), ("requests", load.requests), ("stopping", load.stopping), ("documents", load.documents),
            ("compiler", compiler),
        ]
    }
    // Each start needs a process of its own.
    if task == "t55-cold" { return [("start", StartScenario(stage: stage, engine: engine).cold)] }
    if task == "t55-warm" { return [("start", StartScenario(stage: stage, engine: engine).warm)] }
    if task == "t47" {
        let processes = ProcessScenarios(stage: stage, engine: engine)
        return [
            ("lost", processes.lost), ("moments", processes.moments), ("closing", processes.closing), ("hung", processes.hung),
            ("hidden", processes.hidden), ("network", processes.network), ("owed", processes.owed), ("graphics", processes.graphics),
            ("background", processes.background), ("suspended", processes.suspended),
        ]
    }
    if task == "t52" {
        let security = SecurityScenarios(stage: stage, engine: engine)
        return [
            ("shell", security.shell), ("settings", security.settings), ("manifest", security.manifest), ("forged", security.forged),
            ("names", security.names), ("values", security.values), ("worlds", security.worlds), ("files", security.files),
            ("keys", security.keys),
            ("connections", security.connections), ("deviceFeatures", security.deviceFeatures), ("failures", security.failures),
        ]
    }
    if task == "t50" { return durability(DurabilityScenarios(stage: stage, engine: engine, site: argument("--site")!)) }
    let channel = ChannelScenarios(stage: stage, scripts: scripts)
    let kernel = KernelScenarios(stage: stage, engine: engine)
    return [
        ("refusals", kernel.refusals), ("page", kernel.page), ("named", kernel.named), ("strangers", channel.strangers),
        ("exact", channel.exact), ("vectors", kernel.vectors), ("order", kernel.order), ("sender", channel.sender),
        ("frames", channel.frames), ("documents", kernel.documents), ("unpackaged", channel.unpackaged),
        ("outside", kernel.outside), ("late", channel.late), ("emitted", kernel.emitted),
        ("several", kernel.several), ("closed", channel.closed), ("ending", channel.ending),
        ("leftovers", kernel.leftovers), ("hostEnded", channel.hostEnded), ("restored", channel.restored),
        ("swapped", channel.swapped), ("released", channel.released), ("notifications", kernel.notifications),
        ("runtimeLoss", kernel.runtimeLoss),
    ]
}

/// One process of T50. Its run script starts one after the other.
@MainActor
private func durability(_ kept: DurabilityScenarios) -> [(String, @MainActor () async throws -> Section)] {
    switch argument("--process") {
    case "store": [("values", kept.values), ("order", kept.order), ("room", kept.room), ("left", kept.leave)]
    case "count": [("counter", kept.count)]
    case "accounts": [
        ("counter", kept.counter), ("kept", kept.kept), ("taken", kept.taken), ("closed", kept.closed), ("change", kept.change), ("accounts", kept.accounts),
        // Last: what this begins never ends.
        ("comesBack", kept.comesBack), ("held", kept.held), ("changeHalted", kept.changeHalted),
    ]
    case "erase": [
        ("changeResumed", kept.changeResumed), ("app", kept.app), ("account", kept.account), ("failing", kept.failing),
        ("forLater", kept.leaveForLater), ("eraseHalted", kept.eraseHalted),
    ]
    case "repair": [
        ("eraseResumed", kept.eraseResumed), ("damaged", kept.damaged), ("lost", kept.loseStore), ("repairs", kept.repairs),
        // Last: what this begins never ends.
        ("stuck", kept.stuck),
    ]
    default: preconditionFailure("unknown process")
    }
}
