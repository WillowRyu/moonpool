import CryptoKit
import Foundation
import MoonpoolNativeHTTP
import MoonpoolPortalWeb

private let appA = "com.example.model.a"
private let appB = "com.example.model.b"
private let otherApp = "com.example.model.other"
private let newApp = "com.example.model.new"
private let apps = [appA, appB, otherApp, newApp]
private let anna = HostAccount("anna")!
private let ben = HostAccount("ben")!
private let site = "https://shop.example"
private let short = Duration.milliseconds(200)

private func name(of account: String) -> String {
    [anna.key: "anna", ben.key: "ben", StoredBinding.nobody: "nobody"][account]!
}

private func short(_ app: String) -> String { String(app.split(separator: ".").last!) }

private func subject(_ erasing: Erasing) -> String {
    switch erasing {
    case .app(let identity): short(identity.id)
    case .account(let account): name(of: account.key)
    }
}

/// IL29: accounts and erasing in the registry, against records, stores and values in memory and the real files of
/// the native sessions. Each change runs once to its end, and what a process would leave is copied after every
/// step of it. Then a new process opens the app from each copy, once for every account, and tells what its
/// guest finds there. After that each step fails once, and so does each question about the records and the stores.
@MainActor
final class AccountModel {
    typealias Change = @MainActor (Process) async -> Refusal?

    private let folder: URL

    init(folder: URL) { self.folder = folder }

    func execute() async throws -> [String: Any] {
        [
            "first": try await scenario(World(folder), newApp) { await $0.prepare(newApp, anna) },
            "change": try await scenario(used(), appA) { await $0.prepare(appA, ben) },
            "app": try await scenario(used(), appA, appB) { await $0.erase(.app(MiniAppIdentity(appA)!)) },
            "account": try await scenario(used(), appA, appB) { await $0.erase(.account(anna)) },
            "unregistered": try await scenario(World(folder), newApp) { await $0.erase(.app(MiniAppIdentity(newApp)!)) },
            "together": try await together(), "concerned": try await concerned(),
        ]
    }

    /// Anna has used two apps, and Ben one of them before her. The third is Ben's.
    private func used() async throws -> World {
        let world = World(folder)
        for (app, account) in [(appA, anna), (appB, anna), (otherApp, ben)] {
            _ = try await Process(world).open(app, account)
            world.values[[app, account.key]] = name(of: account.key)
        }
        world.values[[appA, ben.key]] = "ben"
        return world
    }

    /// Does `change` on a copy of `start`, and opens `apps` after each of its steps.
    private func scenario(_ start: World, _ apps: String..., change: Change) async throws -> [String: Any] {
        var left = [("start", start.copy())]
        let whole = Process(start.copy()) { left.append(($0, $1.copy())) }
        let result = await change(whole)
        var afterwards: [[String: Any]] = [], failures: [[String: Any]] = [], unread: [[String: Any]] = []
        for (step, world) in left {
            afterwards.append(try await visits(apps) { Process(world.copy()) }.merging(["after": step]) { $1 })
        }
        for step in whole.fallible {
            let refusal = await change(Process(start.copy(), failing: step))
            let found = try await visits(apps) {
                let process = Process(start.copy(), failing: step)
                _ = await change(process)
                return process
            }
            failures.append(found.merging(["step": step, "result": described(refusal)]) { $1 })
        }
        for question in 1...max(whole.questions, 1) {
            let process = Process(start.copy(), unanswered: question)
            let refusal = await change(process)
            let found = try await visits(apps) {
                let process = Process(start.copy(), unanswered: question)
                _ = await change(process)
                return process
            }
            unread.append(found.merging(["log": process.log, "result": described(refusal)]) { $1 })
        }
        return [
            "log": whole.log, "result": described(result), "afterwards": afterwards, "failures": failures, "unread": unread,
            "blocked": try await blocked(start, apps, change),
        ]
    }

    /// The file with the cookies can neither be replaced nor deleted at first.
    private func blocked(_ start: World, _ apps: [String], _ change: Change) async throws -> [String: Any] {
        func changed() async throws -> (process: Process, refusal: Refusal?) {
            let process = Process(start.copy())
            try process.block(apps[0])
            return (process, await change(process))
        }
        return [
            "result": described(try await changed().refusal),
            "still": try await visits(apps) { try await changed().process },
            "later": try await visits(apps) {
                let process = try await changed().process
                try process.unblock(apps[0])
                return process
            },
        ]
    }

    /// What a guest finds in each of `apps` for each account, every time in a process of its own.
    private func visits(_ apps: [String], _ process: () async throws -> Process) async throws -> [String: Any] {
        var found: [String: Any] = [:]
        for app in apps {
            for account in [anna, ben] { found["\(app) \(name(of: account.key))"] = try await process().open(app, account) }
        }
        return found
    }

    /// Several of them at once: what each caller hears, and in which order the work is done.
    private func together() async throws -> [String: Any] {
        func log(_ steps: @MainActor (Process) async throws -> Void) async throws -> [String] {
            let process = Process(try await used())
            process.hold()
            try await steps(process)
            return process.log
        }
        let a = Erasing.app(MiniAppIdentity(appA)!), all = Erasing.account(anna)
        return [
            "opened while erased": try await log {
                let erased = $0.hear("erase") { await $0.erase(a) }
                try await $0.begun("begin a")
                let opened = $0.hear("open") { await $0.prepare(appA, anna) }
                await $0.hear("other app") { await $0.prepare(otherApp, ben) }.value
                await $0.release(until: erased, opened)
            },
            "erased while opened": try await log {
                let opened = $0.hear("open") { await $0.prepare(appA, ben) }
                try await $0.begun("new a anna")
                let erased = $0.hear("erase") { await $0.erase(a) }
                await opened.value
                await $0.release(until: erased)
            },
            "two at once": try await log {
                let app = $0.hear("app") { await $0.erase(a) }
                try await $0.begun("begin a")
                let account = $0.hear("account") { await $0.erase(all) }
                try await $0.begun("begin anna")
                let again = $0.hear("app again") { await $0.erase(a) }
                await $0.release(until: app, account, again)
            },
            "one app takes long": try await log {
                let erased = $0.hear("account") { await $0.erase(all) }
                try await $0.begun("begin anna")
                await $0.release(appB, until: $0.hear("open") { await $0.prepare(appB, ben) })
                await $0.hear("for anna") { await $0.prepare(appB, anna, short) }.value
                await $0.release(until: erased)
            },
            "another account": try await log {
                await $0.hear("given up") { await $0.prepare(appA, ben, short) }.value
                await $0.release(until: $0.hear("open") { await $0.prepare(appA, anna) })
            },
            "late": try await log {
                await $0.hear("erase") { await $0.erase(a, short) }.value
                await $0.hear("open") { await $0.prepare(appA, anna, short) }.value
                await $0.release(until: $0.hear("open again") { await $0.prepare(appA, anna) })
            },
            "two accounts": try await log { process in
                let opening = try process.registry().reserve(MiniAppIdentity(appA)!, for: anna)
                await process.hear("ben") { await $0.prepare(appA, ben) }.value
                await process.hear("anna") { await $0.prepare(appA, anna) }.value
                opening.close()
                await process.release(until: process.hear("ben later") { await $0.prepare(appA, ben) })
            },
        ]
    }

    /// An erasing for Anna that does not end: which app is closed for whom.
    private func concerned() async throws -> [String: Any] {
        let process = Process(try await used(), failing: "values")
        _ = await process.erase(.account(anna))
        var result: [String: Any] = [:]
        for app in apps {
            for account in [anna, ben] { result["\(app) \(name(of: account.key))"] = described(await process.prepare(app, account)) }
        }
        return result
    }

    private func described(_ refusal: Refusal?) -> Any { refusal.map { "\($0)" } ?? NSNull() }

    /// Everything that outlives a process. What a guest leaves is the name of its account.
    @MainActor
    final class World {
        var bindings: [StoredBinding] = []
        var erasings: Set<Erasing> = []

        /// What each store holds. An empty one holds "".
        var stores: [UUID: String] = [:]

        /// By app and account.
        var values: [[String]: String] = [:]
        let cookies: URL
        private let folder: URL

        init(_ folder: URL) {
            self.folder = folder
            cookies = folder.appending(path: UUID().uuidString)
        }

        func copy() -> World {
            let copy = World(folder)
            (copy.bindings, copy.erasings, copy.stores, copy.values) = (bindings, erasings, stores, values)
            try? FileManager.default.copyItem(at: cookies, to: copy.cookies)
            return copy
        }
    }

    /// One process of the host app. The first step with the name `failing` fails, the question with the number `unanswered`
    /// has no answer, and `after` hears of every other step.
    @MainActor
    final class Process: RegistrationStore, StoreDirectory {
        private struct Failure: Error {}

        private(set) var log: [String] = []

        /// The steps so far that can fail.
        private(set) var fallible: [String] = []

        /// How often the library has asked for the records or the stores.
        private(set) var questions = 0
        private let world: World
        private var failing: String?
        private let unanswered: Int?
        private let after: (String, World) -> Void
        private let sessions: NativeSessions
        private var isHolding = false
        private var held: [(app: String, isFree: CheckedContinuation<Void, Never>)] = []

        init(
            _ world: World, failing: String? = nil, unanswered: Int? = nil, after: @escaping (String, World) -> Void = { _, _ in }
        ) {
            self.world = world
            self.failing = failing
            self.unanswered = unanswered
            self.after = after
            sessions = NativeSessions(directory: world.cookies)
        }

        func registry(_ limit: Duration = .seconds(20)) -> PortalRegistry {
            PortalRegistry(records: self, stores: self, sessions: sessions, limit: limit)
        }

        func prepare(_ app: String, _ account: HostAccount, _ limit: Duration = .seconds(20)) async -> Refusal? {
            do throws(Refusal) {
                let opening = try registry().reserve(MiniAppIdentity(app)!, for: account)
                defer { opening.close() }
                _ = try await registry(limit).prepare(opening)
                return nil
            } catch { return error }
        }

        func erase(_ erasing: Erasing, _ limit: Duration = .seconds(20)) async -> Refusal? {
            do throws(Refusal) {
                try await registry(limit).erase(erasing) { try await self.eraseValues(erasing) }
                return nil
            } catch { return error }
        }

        /// As `BridgedPortals` does it: what is unfinished first. The guest looks, and leaves its own.
        func open(_ app: String, _ account: HostAccount) async throws -> [String: Any] {
            registry().resume { try await self.eraseValues($0) }
            if let refusal = await prepare(app, account) { return ["refused": "\(refusal)"] }
            let store = MiniAppIdentity(app)!.storeID, services = NativeServices(session: sessions.of(app), origins: ServiceOrigins([site])!)
            func call(_ method: String, _ parameters: [String: Any]) async throws -> [String: Any] {
                let parameters = String(decoding: try JSONSerialization.data(withJSONObject: parameters.merging(["url": site + "/"]) { $1 }), as: UTF8.self)
                let answer = await withCheckedContinuation { continuation in
                    services.take(method, parameters, body: nil, isCurrent: { true }) { continuation.resume(returning: $0) }?.begin {}
                }
                return try JSONSerialization.jsonObject(with: Data(answer![0].utf8)) as! [String: Any]
            }
            let cookies = (try await call("cookies.get", [:])["result"] as? [String: Any])?["cookies"] as? [[String: Any]]
            func found(_ text: String?) -> Any { text.flatMap { $0.isEmpty ? nil : $0 } ?? NSNull() }
            let result: [String: Any] = [
                "browser": found(world.stores[store]), "session": cookies == nil ? "no answer" : found(cookies!.first?["value"] as? String),
                "values": found(world.values[[app, account.key]]),
            ]
            let name = name(of: account.key)
            world.stores[store] = name
            _ = try await call("cookies.set", ["name": "who", "value": name, "path": "/", "maxAge": 86_400])
            return result
        }

        private func cookies(of app: String) -> URL {
            // The name of the file is a digest, as T50's sessions check it.
            world.cookies.appending(path: SHA256.hash(data: Data(app.utf8)).map { String(format: "%02x", $0) }.joined())
        }

        /// Nothing can replace or delete the file with the cookies of `app`.
        func block(_ app: String) throws {
            try? FileManager.default.removeItem(at: cookies(of: app))
            try FileManager.default.createDirectory(at: cookies(of: app).appending(path: "something"), withIntermediateDirectories: true)
        }

        func unblock(_ app: String) throws { try FileManager.default.removeItem(at: cookies(of: app)) }

        /// From here on no store gets empty before `release`.
        func hold() { isHolding = true }

        /// Lets go of the work one by one, or only of that for `app`, until each of `answers` is there.
        func release(_ app: String? = nil, until answers: Task<Void, Never>...) async {
            var open = answers.count
            for answer in answers {
                Task {
                    await answer.value
                    open -= 1
                }
            }
            while open > 0 {
                if let next = held.firstIndex(where: { app == nil || $0.app == app }) { held.remove(at: next).isFree.resume() }
                try? await Task.sleep(for: .milliseconds(5))
            }
        }

        /// Writes down when the caller `who` hears its answer, and what.
        func hear(_ who: String, _ work: @escaping @MainActor (Process) async -> Refusal?) -> Task<Void, Never> {
            Task {
                let refusal = await work(self)
                log.append("\(who): \(refusal.map { "\($0)" } ?? "done")")
            }
        }

        func begun(_ step: String) async throws { try await wait(step) { self.log.contains(step) } }

        private func step(_ name: String, canFail: Bool = true, _ work: () -> Void) throws {
            if canFail, !fallible.contains(name) { fallible.append(name) }
            if name == failing {
                failing = nil
                throw Failure()
            }
            work()
            log.append(name)
            after(name, world)
        }

        private func eraseValues(_ erasing: Erasing) async throws {
            try step("values") {
                world.values = world.values.filter { cell, _ in
                    switch erasing {
                    case .app(let identity): cell[0] != identity.id
                    case .account(let account): cell[1] != account.key
                    }
                }
            }
        }

        private func asked() throws {
            questions += 1
            if questions == unanswered { throw Failure() }
        }

        func bindings() throws -> [StoredBinding] {
            try asked()
            return world.bindings
        }

        func record(_ binding: StoredBinding) throws {
            try step("\(binding.stage) \(short(binding.id)) \(name(of: binding.account))") {
                world.bindings = world.bindings.filter { $0.id != binding.id } + [binding]
            }
        }

        func erasings() throws -> Set<Erasing> {
            try asked()
            return world.erasings
        }

        func begin(_ erasing: Erasing) throws { try step("begin \(subject(erasing))") { world.erasings.insert(erasing) } }
        func end(_ erasing: Erasing) throws { try step("end \(subject(erasing))") { world.erasings.remove(erasing) } }

        func identifiers() async throws -> Set<UUID> {
            await Task.yield()
            try asked()
            return Set(world.stores.keys)
        }

        func create(_ id: UUID) async -> Bool {
            await Task.yield()
            return (try? step("create \(app(of: id))") { if world.stores[id] == nil { world.stores[id] = "" } }) != nil
        }

        func remove(_ id: UUID) async {
            if isHolding { await withCheckedContinuation { held.append((fullName(of: id), $0)) } }
            try? step("remove \(app(of: id))", canFail: false) { world.stores[id] = nil }
        }

        /// Which app has this store. A test knows it, WebKit does not.
        private func fullName(of id: UUID) -> String { apps.first { MiniAppIdentity($0)!.storeID == id }! }
        private func app(of id: UUID) -> String { short(fullName(of: id)) }
    }
}
