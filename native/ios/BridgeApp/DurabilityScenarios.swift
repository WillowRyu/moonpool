import CryptoKit
import Foundation
import MoonpoolGuestBridge
import MoonpoolHostRuntime
import MoonpoolNativeHTTP
import MoonpoolPortalWeb
import WebKit
import os

private let appA = "com.example.kept.a"
private let appB = "com.example.kept.b"
private let appC = "com.example.kept.c"
private let lostApp = "com.example.kept.lost"
private let anna = HostAccount("anna")!
private let ben = HostAccount("ben")!

private func name(of account: String) -> String {
    [
        anna.key: "anna", ben.key: "ben", HostAccount.noAccounts.key: "nobody", HostAccount("none")!.key: "none", StoredBinding.nobody: "empty",
    ][account]!
}

private func digest(_ text: String) -> String { SHA256.hash(data: Data(text.utf8)).map { String(format: "%02x", $0) }.joined() }

/// What a page leaves in the browser store. The run script looks for it on the disk too.
private func mark(of name: String) -> String { String(digest("mark of \(name)").prefix(16)) }

/// WebKit's own stores, for a test that watches or changes one step.
@MainActor
private final class WatchedStores: StoreDirectory {
    private let real = WebKitStores()

    /// Runs when the library asks which stores there are.
    var whenListed: () -> Void = {}

    /// Runs before a store is deleted. False if that never ends.
    var beforeRemoving: (UUID) -> Bool = { _ in true }

    func identifiers() async throws -> Set<UUID> {
        whenListed()
        return try await real.identifiers()
    }

    func create(_ id: UUID) async -> Bool { await real.create(id) }

    func remove(_ id: UUID) async {
        guard beforeRemoving(id) else { return await withUnsafeContinuation { (_: UnsafeContinuation<Void, Never>) in } }
        await real.remove(id)
    }
}

/// The values of the library's own storage, except that they cannot be deleted while it `fails`.
private final class FaultyStorage: StorageProvider {
    private struct Failure: Error {}

    private let real: DeviceStorage
    private let failing = OSAllocatedUnfairLock(initialState: true)

    init(_ real: DeviceStorage) { self.real = real }

    func recover() { failing.withLock { $0 = false } }

    func get(_ partition: StoragePartition, key: StorageKey) -> Task<String?, any Error> { real.get(partition, key: key) }
    func set(_ partition: StoragePartition, key: StorageKey, value: String) -> Task<Void, any Error> { real.set(partition, key: key, value: value) }
    func delete(_ partition: StoragePartition, key: StorageKey) -> Task<Void, any Error> { real.delete(partition, key: key) }

    func eraseApp(_ miniAppId: String) async throws {
        if failing.withLock({ $0 }) { throw Failure() }
        try await real.eraseApp(miniAppId)
    }

    func eraseAccount(_ account: String) async throws { try await real.eraseAccount(account) }
}

/// T50: what mini apps have stored, over several processes of the host app, for several accounts, and after an
/// erasing. The run script starts one process for each group of stages and ends it afterwards.
@MainActor
final class DurabilityScenarios: PortalScenarios {
    private let site: String
    private let told: OSAllocatedUnfairLock<[String]>
    private let storage: DeviceStorage
    private let records = FileRegistrationStore()

    /// What an earlier process has left. The library goes on with it at once.
    private let unfinished: [String]
    private var library: BridgedPortals!
    private var counting: Task<Void, Never>?

    /// `site` is the service of the fixture.
    init(stage: StageController, engine: MoonpoolHostEngine, site: String) {
        self.site = site
        let told = OSAllocatedUnfairLock<[String]>(initialState: [])
        self.told = told
        storage = DeviceStorage { partition, error in
            told.withLock { $0.append("\(partition.miniAppId) \(name(of: partition.account)) \(type(of: error))") }
        }
        unfinished = Self.names(try! records.erasings())
        super.init(stage: stage, engine: engine, host: .bridge(granting: ["storage", "http", "cookies"]))
        library = portals()
    }

    // MARK: The first process

    /// ID02: values and names, for an app and an account, while another app and another account have their own.
    func values() async throws -> Section {
        let a = try await opened(appA, anna)
        _ = try await a.page.run("\(client) for (const [key, value] of __t49.entries(texts)) await client.call('storage.set', { key, value });", ["texts": texts()])
        let result: Section = ["read": try await entries(a)]
        close(a)
        return result
    }

    /// ID03: a hundred changes of one entry at once, one deletion, and what this Portal and another one read after them.
    func order() async throws -> Section {
        let a = try await opened(appA, anna), other = try await opened(appA, anna)
        let last = try await a.page.run("""
            \(client)
            const changes = [];
            for (let value = 0; value < 100; value += 1) changes.push(client.call('storage.set', { key: 'order', value }));
            const last = client.call('storage.get', { key: 'order' });
            await Promise.all(changes);
            await client.call('storage.set', { key: 'gone', value: 1 });
            await client.call('storage.delete', { key: 'gone' });
            return (await last).value;
            """)
        let result: Section = ["last": last, "other": try await get("order", other), "deleted": try await get("gone", other)]
        close(a)
        close(other)
        return result
    }

    /// ID04: entries of 1 MiB until there is no room, and what still works then.
    func room() async throws -> Section {
        let c = try await opened(appC, anna)
        let seen = try await c.page.run("""
            \(client)
            // The key takes 14 octets and the quotation marks two.
            const block = (letter) => letter.repeat((1 << 20) - 16);
            const set = (number, letter) => attempt('storage.set', { key: 'block ' + number, value: block(letter) });
            const letters = async (count) => {
              const found = [];
              for (let number = 0; number < count; number += 1) {
                const { value } = await client.call('storage.get', { key: 'block ' + number });
                found.push(value === null ? null : value === block(value[0]) ? value[0] : 'damaged');
              }
              return found;
            };
            let count = 0;
            let refusal = await set(count, 'a');
            while (refusal.value !== undefined && count < 20) refusal = await set((count += 1), 'a');
            const result = { count, refusal, full: await letters(count + 1) };
            result.small = await attempt('storage.set', { key: 'small', value: 'fits' });
            result.replaced = await set(0, 'b');
            result.deleted = await attempt('storage.delete', { key: 'block 1' });
            result.again = await set(count, 'c');
            result.after = await letters(count + 1);
            result.kept = (await client.call('storage.get', { key: 'small' })).value;
            return result;
            """)
        close(c)
        return ["seen": seen, "told": told.withLock { $0 }]
    }

    /// ID05: three apps sign in at the service and leave something in every store. One gets a cookie for ten seconds.
    func leave() async throws -> Section {
        var result: Section = ["a": try await visit(appA, anna), "b": try await visit(appB, anna), "c": try await visit(appC, anna)]
        let a = try await opened(appA, anna)
        _ = try await a.page.run("\(client) \(request) await request('soon'); await request('withSoon');")
        close(a)
        result["files"] = files()
        result["at"] = Date.now.timeIntervalSince1970
        return result
    }

    // MARK: Processes that are ended while a page stores

    /// ID06: the entry that the page of the last process was writing when that ended.
    func counter() async throws -> Section {
        let a = try await opened(appA, anna)
        defer { close(a) }
        return try await counted(a)
    }

    private func counted(_ a: Opened) async throws -> Section {
        try await a.page.run("""
            \(client)
            const { value } = await client.call('storage.get', { key: 'counter' });
            return value && { count: value.count, whole: value.text === __t49.text(value.count) };
            """)
    }

    /// The same, and then the page counts on until the process ends. A file says how far it has got an answer.
    func count() async throws -> Section {
        let a = try await opened(appA, anna)
        let before = try await counted(a)
        _ = try await a.page.start("""
            \(client)
            const { value } = await client.call('storage.get', { key: 'counter' });
            for (let count = (value?.count ?? 0) + 1; ; count += 1) {
              await client.call('storage.set', { key: 'counter', value: { count, text: __t49.text(count) } });
              window.answered = count;
            }
            """)
        counting = Task {
            while true {
                if let answered = try? await a.page.read("window.answered ?? null") as? Int {
                    try? Data("\(answered)".utf8).write(to: .documentsDirectory.appending(path: "t50-answered"), options: .atomic)
                }
                try? await Task.sleep(for: .milliseconds(10))
            }
        }
        return before
    }

    // MARK: A later process, with two accounts

    /// ID02, ID03, ID05: what is there after the end of the others.
    func kept() async throws -> Section {
        let a = try await opened(appA, anna), b = try await opened(appB, anna)
        var result: Section = [
            "read": try await entries(a), "order": try await get("order", a), "deleted": try await get("gone", a), "other app": try await entries(b),
            "at": Date.now.timeIntervalSince1970,
        ]
        close(a)
        close(b)
        result["a"] = try await visit(appA, anna)
        result["b"] = try await visit(appB, anna)
        return result
    }

    /// ID09: while one account has the app open, or somebody holds it for that account, it does not open for another.
    func taken() async throws -> Section {
        let before = endings.count
        let reservation = try web.reserve(registration(appA), for: anna)
        var result: Section = ["while reserved": try await refusal(appA, ben)]
        let open = try await opened(appA, anna)
        reservation.close()
        result["while open"] = try await refusal(appA, ben)
        result["goes on"] = try await get("kept", open)
        let neighbour = try await opened(appA, anna)
        close(open)
        result["while the last one is open"] = try await refusal(appA, ben)
        close(neighbour)
        result["endings"] = Array(endings[before...])
        return result
    }

    /// ID16: whether this process has the values of A open while Portals of A come and go beside one of B. The last one ends because
    /// the host app closes it, because its page has lost its process, and because the next account comes. Then what was asked for before.
    func closed() async throws -> Section {
        func use() async throws -> Opened {
            let a = try await opened(appA, anna)
            _ = try await get("kept", a)
            return a
        }
        let other = try await opened(appB, anna)
        let first = try await use(), second = try await use()
        var result: Section = ["two": isOpen(appA, anna)]
        close(first)
        try await settle()
        result["one"] = isOpen(appA, anna)
        result["goes on"] = try await get("kept", second)
        close(second)
        result["none"] = try await staysOpen(appA, anna)
        let lost = try await use()
        result["again"] = isOpen(appA, anna)
        lost.page.webView.endProcess()
        result["page lost"] = try await staysOpen(appA, anna)
        close(lost)
        // Nothing waits in between, so the next account is there before the host has heard of the end.
        close(try await use())
        let next = try await open(appA, ben, nil)
        result["next account"] = try await staysOpen(appA, anna)
        next.close()
        close(other)

        let app = "com.example.kept.busy", partition = StoragePartition(miniAppId: app, account: anna.key), last = StorageKey("last")
        result["first"] = try await storage.get(partition, key: last).value
        // The file is open, and most of these wait when it is to be closed.
        let changes = (0..<500).map { storage.set(partition, key: last, value: "\($0)") }
        storage.release(partition)
        var stored = 0
        for change in changes where (try? await change.value) != nil { stored += 1 }
        result["stored"] = stored
        result["released"] = try await staysOpen(app, anna)
        result["last"] = try await storage.get(partition, key: last).value
        try await storage.eraseApp(app)
        return result
    }

    private func isOpen(_ app: String, _ account: HostAccount) -> Bool {
        let file = "/\(digest(app))-\(digest(account.key)).db"
        return (0..<getdtablesize()).contains { descriptor in
            var path = [UInt8](repeating: 0, count: Int(MAXPATHLEN))
            return fcntl(descriptor, F_GETPATH, &path) == 0 && String(decoding: path.prefix { $0 != 0 }, as: UTF8.self).contains(file)
        }
    }

    /// The runtime, its queue and that of the file have to get there first.
    private func staysOpen(_ app: String, _ account: HostAccount) async throws -> Bool {
        let end = ContinuousClock.now + .seconds(5)
        while isOpen(app, account) {
            guard ContinuousClock.now < end else { return true }
            try await Task.sleep(for: .milliseconds(20))
        }
        return false
    }

    /// ID07: a page that stores without pause until its Portal closes, and the next account at once. Then the same with a
    /// page that also never returns from its script. The files of the store say more than the next page can find.
    func change() async throws -> Section {
        var result: Section = [:]
        func change(_ what: String, _ account: HostAccount, _ next: HostAccount, _ code: String, _ hasStarted: (Opened) async throws -> Void) async throws {
            let left = mark(of: name(of: account.key))
            let page = try await opened(appA, account)
            _ = try await page.page.run("__t49.\(code);")
            try await hasStarted(page)
            let before = try written(left, appA)
            close(page)
            let guest = try await opened(appA, next)
            let atOnce = try await guest.page.run("return __t49.look();")
            try await Task.sleep(for: .seconds(1))
            result[what] = [
                "before": before, "atOnce": atOnce, "later": try await guest.page.run("return __t49.look();"),
                "after": try written(left, appA),
            ]
            close(guest)
        }
        try await change("stores", anna, ben, "leaveWithoutPause('\(mark(of: "anna"))')") { page in
            _ = try await wait(for: "a page that stores") { (try await page.page.read("__t49.rounds") as? Int).flatMap { $0 >= 3 ? true : nil } }
        }
        try await change("hangs", ben, anna, "leave('\(mark(of: "ben"))').then(() => __t49.storeAndHang())") { _ in try await Task.sleep(for: .seconds(1)) }
        return result
    }

    /// ID07: a store that is there again right after WebKit has removed it. The late work of a page does so too, but not each time.
    func comesBack() async throws -> Section {
        let stores = WebKitStores(), id = UUID()
        var result: Section = ["before": await stores.create(id)]
        let back = Task {
            _ = try await wait(for: "the removal", every: .milliseconds(5)) { try await stores.identifiers().contains(id) ? nil : true }
            return await stores.create(id)
        }
        await stores.remove(id)
        result["again"] = try await back.value
        result["after"] = try await stores.identifiers().contains(id)
        return result
    }

    /// ID07: every account in turn finds its own.
    func accounts() async throws -> Section {
        var result: Section = [:]
        for (step, account) in [
            ("ben", ben), ("ben again", ben), ("anna", anna), ("nobody", HostAccount.noAccounts), ("named none", HostAccount("none")!), ("anna again", anna),
        ] { result[step] = try await visit(appA, account) }
        return result
    }

    /// ID07: the host app holds the view of an ended Portal, so WebKit does not delete the store. The app opens once it is let go of.
    func held() async throws -> Section {
        var view: WKWebView? = try await closedView(appB, anna)
        let portals = portals(limit: .seconds(1))
        var result: Section = ["while held": try await refusal(appB, ben, portals), "record": record(appB), "view": view != nil]
        view = nil
        result["then"] = try await visit(appB, ben)
        result["anna"] = try await visit(appB, anna)
        return result
    }

    private func closedView(_ app: String, _ account: HostAccount) async throws -> WKWebView {
        let portal = try await opened(app, account)
        defer { close(portal) }
        return portal.page.webView
    }

    /// ID10: the process ends while the data of one account is being deleted for the next.
    func changeHalted() async throws -> Section {
        let portals = halting()
        return ["result": try await refusal(appA, ben, portals), "record": record(appA)]
    }

    /// ID10: and the next process.
    func changeResumed() async throws -> Section {
        var result: Section = ["record": record(appA), "files": files()]
        result["anna"] = try await visit(appA, anna)
        result["ben"] = try await visit(appA, ben)
        return result
    }

    // MARK: Erasing

    /// ID11: all data of one app, with one Portal that is open, one that is being opened, and a reservation.
    func app() async throws -> Section {
        // Without the view, which nobody may hold afterwards.
        let open = try await opened(appA, ben).bridged.portal, other = try await opened(appB, anna)
        let reservation = try web.reserve(registration(appA), for: ben)
        let before = endings.count
        var result = try await erasedWhileOpening(.app(MiniAppIdentity(appA)!), appA, ben)
        try await settle()
        result["endings"] = Array(endings[before...])
        result["active"] = open.isActive
        result["reserved"] = reservation.refusal.map { "\($0)" }
        result["other app"] = try await get("kept", other)
        result["files"] = files()
        result["record"] = record(appA)
        result["on the disk"] = try written(mark(of: "ben"), appA)
        close(other)
        for (step, app, account) in [("anna", appA, anna), ("ben", appA, ben), ("b", appB, anna)] { result[step] = try await visit(app, account) }
        return result
    }

    /// What becomes of an opening that has just begun when the host app erases something.
    private func erasedWhileOpening(_ erasing: Erasing, _ app: String, _ account: HostAccount) async throws -> Section {
        let stores = WatchedStores()
        var erased: Task<String, Never>?
        stores.whenListed = { [unowned self] in if erased == nil { erased = Task { await self.erase(library, erasing) } } }
        let opening = try await refusal(app, account, portals(stores))
        return ["opening": opening, "result": await erased!.value]
    }

    /// ID11: all data of one account, while one app is open for it, another is being opened for it and still has the
    /// data of somebody else, and a third is open for somebody else.
    func account() async throws -> Section {
        let theirs = try await opened(appB, anna).bridged.portal, other = try await opened(appA, ben)
        let used = try await visit(appC, ben)
        let before = endings.count
        var result = try await erasedWhileOpening(.account(anna), appC, anna)
        try await settle()
        result["c for ben"] = used
        result["endings"] = Array(endings[before...])
        result["active"] = [theirs.isActive, other.bridged.portal.isActive]
        result["goes on"] = try await get("kept", other)
        result["files"] = files()
        close(other)
        for (step, app, account) in [("a for ben", appA, ben), ("a", appA, anna), ("b", appB, anna), ("c", appC, anna)] {
            result[step] = try await visit(app, account)
        }
        return result
    }

    /// ID11: the store of one app never gets empty. The other app of the account ends at once, and does not wait for it.
    func stuck() async throws -> Section {
        let open = try await opened(appB, anna).bridged.portal
        let portals = halting(appA)
        let erased = Task { await erase(portals, .account(anna)) }
        _ = try await wait(for: "the end of the Portal") { open.isActive ? nil : true }
        let guest = try await opened(appB, ben, portals)
        var result: Section = ["b for ben": try await guest.page.run("return __t49.look();")]
        close(guest)
        result["result"] = await erased.value
        result["a for ben"] = try await refusal(appA, ben, portals)
        result["b for anna"] = try await refusal(appB, anna, portals)
        result["unfinished"] = Self.names(try records.erasings())
        return result
    }

    /// ID12: the values cannot be deleted at first. Nothing opens before a second attempt has succeeded.
    func failing() async throws -> Section {
        let faulty = FaultyStorage(storage)
        let portals = BridgedPortals(engine: engine, web: web, storage: faulty)
        var result: Section = [
            "result": await erase(portals, .app(MiniAppIdentity(appA)!)), "unfinished": Self.names(try records.erasings()),
            "opened": try await refusal(appA, anna, portals), "still": Self.names(try records.erasings()),
        ]
        faulty.recover()
        result["then"] = try await refusal(appA, anna, portals)
        result["left"] = Self.names(try records.erasings())
        result["anna"] = try await visit(appA, anna)
        return result
    }

    /// ID13: the process ends while an app is being erased.
    func eraseHalted() async throws -> Section {
        ["result": await erase(halting(), .app(MiniAppIdentity(appA)!)), "unfinished": Self.names(try records.erasings())]
    }

    /// ID13: the next process ends it without being asked, and only then is anything opened.
    func eraseResumed() async throws -> Section {
        _ = try await wait(for: "the end of the erasing") { try records.erasings().isEmpty ? true : nil }
        var result: Section = ["unfinished": unfinished, "files": files(), "record": record(appA)]
        result["anna"] = try await visit(appA, anna)
        result["b"] = try await visit(appB, anna)
        return result
    }

    // MARK: Data that is damaged or lost

    /// ID14: the file with the values of one app and the one with its cookies, before this process has used them.
    func damaged() async throws -> Section {
        let values = folder("values").appending(path: "\(digest(appC))-\(digest(anna.key)).db")
        let octets = Data(repeating: UInt8(ascii: "x"), count: try Data(contentsOf: values).count)
        for file in [values, URL(filePath: values.path + "-wal"), folder("cookies").appending(path: digest(appC))]
        where FileManager.default.fileExists(atPath: file.path) { try octets.write(to: file) }
        let c = try await opened(appC, anna), other = try await opened(appB, anna)
        let seen = try await c.page.run("""
            \(client)
            const request = (step) => attempt('http.request', { url: '\(site)/shop/?case=T50&step=' + step, method: 'GET', credentials: 'include' });
            return {
              get: await attempt('storage.get', { key: 'kept' }),
              set: await attempt('storage.set', { key: 'kept', value: 1 }),
              delete: await attempt('storage.delete', { key: 'kept' }),
              request: await request('never'),
              cookies: await attempt('cookies.get', { url: '\(site)/' }),
              reset: await attempt('http.resetSession', {}),
              requestAfterReset: (await request('afterReset')).value?.status,
            };
            """)
        var result: Section = [
            "seen": seen, "told": told.withLock { $0 }, "other app": try await get("kept", other), "octets": octets.count,
            "left as it was": try Data(contentsOf: values) == octets,
        ]
        close(c)
        close(other)
        result["erased"] = await erase(library, .app(MiniAppIdentity(appC)!))
        result["c"] = try await visit(appC, anna)
        result["c again"] = try await visit(appC, anna)
        return result
    }

    /// For ID15: an app whose store is lost before the next process has touched it.
    func leaveForLater() async throws -> Section { try await visit(lostApp, anna) }

    /// ID07, ID15: the store of an app is to go while the process cannot open any file. WebKit names no store then.
    func loseStore() async throws -> Section {
        let id = MiniAppIdentity(lostApp)!.storeID, stores = WebKitStores()
        var result: Section = ["before": try await stores.identifiers().contains(id)]
        var limit = rlimit()
        getrlimit(RLIMIT_NOFILE, &limit)
        let free = Darwin.open("/dev/null", O_RDONLY)
        Darwin.close(free)
        var none = limit
        none.rlim_cur = rlim_t(free)
        setrlimit(RLIMIT_NOFILE, &none)
        var isGone = false
        let removal = Task {
            await stores.remove(id)
            isGone = true
        }
        result["named by WebKit"] = await WKWebsiteDataStore.allDataStoreIdentifiers.count
        result["named by the library"] = (try? await stores.identifiers())?.count
        try? await Task.sleep(for: .milliseconds(800))
        result["gone"] = isGone
        setrlimit(RLIMIT_NOFILE, &limit)
        await removal.value
        result["after"] = try await stores.identifiers().contains(id)
        return result
    }

    /// ID15: every refusal that would last for ever, and the same app after an erasing.
    func repairs() async throws -> Section {
        var result: Section = ["store lost": try await repaired(lostApp)]
        func damage(_ what: String, _ change: (StoredBinding) async throws -> Void) async throws {
            try await change(try records.bindings().first { $0.id == appC }!)
            result[what] = try await repaired(appC)
        }
        func changed(_ binding: StoredBinding, origin: String? = nil, rule: String? = nil) throws {
            try records.record(StoredBinding(id: binding.id, origin: origin ?? binding.origin, store: binding.store, rule: rule ?? binding.rule,
                                             stage: binding.stage, account: binding.account))
        }
        try await damage("record lost") { binding in
            let file = URL.applicationSupportDirectory.appending(path: "Moonpool/portal-registrations.json")
            var stored = try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as! Section
            stored["bindings"] = (stored["bindings"] as! [Section]).filter { $0["id"] as? String != binding.id }
            try JSONSerialization.data(withJSONObject: stored).write(to: file)
        }
        try await damage("record of another origin") { try changed($0, origin: "moonpool://com.example.old") }
        try await damage("store of another rule") { try changed($0, rule: "") }
        try await damage("cookie in the browser store") { binding in
            // Kept until a call after the write, because WebKit loses the cookie of a store that ends at once.
            let store = WKWebsiteDataStore(forIdentifier: binding.store)
            await store.httpCookieStore.setCookie(HTTPCookie(properties: [
                .name: "stray", .value: "1", .domain: binding.id, .path: "/", .expires: Date.now + 86_400,
            ])!)
            await store.httpCookieStore.setCookiePolicy(.disallow)
        }
        let others = try records.bindings().filter { $0.id != appC }
        try await damage("records unreadable") { _ in
            let file = URL.applicationSupportDirectory.appending(path: "Moonpool/portal-registrations.json")
            let good = try Data(contentsOf: file), damaged = Data(good.dropLast(1))
            try damaged.write(to: file)
            result["while the records are unreadable"] = [
                "refused": try await refusal(appC, anna), "erased": await erase(library, .app(MiniAppIdentity(appC)!)),
                "unchanged": try Data(contentsOf: file) == damaged,
            ]
            // The way out for a host app: without the file every store is one that nothing accounts for.
            try FileManager.default.removeItem(at: file)
        }
        for binding in others { try records.record(binding) }
        return result
    }

    private func repaired(_ app: String) async throws -> Section {
        ["refused": try await refusal(app, anna), "erased": await erase(library, .app(MiniAppIdentity(app)!)), "then": try await visit(app, anna)]
    }

    // MARK: What the stages share

    /// The library with other `stores`, and with a limit for the time that something may take.
    private func portals(_ stores: any StoreDirectory = WebKitStores(), limit: Duration = .seconds(10)) -> BridgedPortals {
        let registry = PortalRegistry(records: records, stores: stores, limit: limit)
        let web = PortalWeb(registry: registry, onRetire: { [unowned self] portal, refusal in ended(portal, refusal) })
        return BridgedPortals(engine: engine, web: web, storage: storage)
    }

    /// With stores that never say that one is gone, or only not that of `app`, as if the process ended before.
    private func halting(_ app: String? = nil) -> BridgedPortals {
        let stores = WatchedStores(), id = app.map { MiniAppIdentity($0)!.storeID }
        stores.beforeRemoving = { id != nil && $0 != id }
        return portals(stores, limit: .milliseconds(1_500))
    }

    private func open(_ app: String, _ account: HostAccount, _ portals: BridgedPortals?) async throws(Refusal) -> BridgedPortal {
        try await (portals ?? library).open(registration(app, services: [site]), for: account, host) { loader in
            WatchingHandler(loader: loader) { hook($0, "t41-hook.js", "t50-hook.js", "t49-page.js") }
        }
    }

    /// Opens `app` and starts its session.
    private func opened(_ app: String, _ account: HostAccount, _ portals: BridgedPortals? = nil) async throws -> Opened {
        let opened = show(try await open(app, account, portals))
        _ = try await opened.page.next().run("\(client) return client.initialize();")
        return opened
    }

    private func close(_ portal: Opened) {
        portal.close()
        portal.page.letGo()
    }

    /// Why `app` does not open for `account`.
    private func refusal(_ app: String, _ account: HostAccount, _ portals: BridgedPortals? = nil) async throws -> String {
        do throws(Refusal) {
            try await open(app, account, portals).close()
            return "opened"
        } catch { return "\(error)" }
    }

    private func erase(_ portals: BridgedPortals, _ erasing: Erasing) async -> String {
        do throws(Refusal) {
            try await portals.erase(erasing)
            return "erased"
        } catch { return "\(error)" }
    }

    /// What a guest finds of its own: in the browser store, among its values and in its native session. The fixture has
    /// the cookies that the request carried. Then it leaves the name of its account in each of them.
    private func visit(_ app: String, _ account: HostAccount) async throws -> Section {
        let name = name(of: account.key)
        let portal = try await opened(app, account)
        defer { close(portal) }
        return try await portal.page.run("""
            \(client) \(request)
            const found = {
              browser: await __t49.look(),
              value: (await client.call('storage.get', { key: 'kept' })).value,
              status: (await request('look')).status,
            };
            await __t49.leave('\(mark(of: name))');
            await client.call('storage.set', { key: 'kept', value: '\(name)' });
            await request('signIn-\(name)');
            await request('signedIn');
            return found;
            """)
    }

    private func record(_ app: String) -> Any {
        (try? records.bindings())?.first { $0.id == app }.map { "\($0.stage) \(name(of: $0.account))" } ?? NSNull()
    }

    private static func names(_ erasings: Set<Erasing>) -> [String] {
        erasings.map { if case .app(let identity) = $0 { identity.id } else { "an account" } }.sorted()
    }

    private func folder(_ name: String) -> URL { .applicationSupportDirectory.appending(path: "Moonpool/\(name)") }

    /// The names of all files that the library has.
    private func files() -> Section {
        var result: Section = [:]
        for name in ["values", "cookies"] { result[name] = ((try? FileManager.default.contentsOfDirectory(atPath: folder(name).path)) ?? []).sorted() }
        return result
    }

    /// In how many files of the store of `app` the text is. WebKit writes some in one octet for a character and some in two.
    private func written(_ text: String, _ app: String) throws -> Int {
        let store = URL.libraryDirectory.appending(path: "WebKit/\(Bundle.main.bundleIdentifier!)/WebsiteDataStore")
        let folder = store.appending(path: MiniAppIdentity(app)!.storeID.uuidString.lowercased())
        let forms = [text.data(using: .utf8)!, text.data(using: .utf16LittleEndian)!]
        return (FileManager.default.enumerator(at: folder, includingPropertiesForKeys: nil)?.allObjects as? [URL] ?? []).count { file in
            // A file can go while this looks at it.
            guard let data = try? Data(contentsOf: file) else { return false }
            return forms.contains { data.range(of: $0) != nil }
        }
    }

    private func get(_ key: String, _ portal: Opened) async throws -> Section {
        try await portal.page.run("\(client) return (await client.call('storage.get', { key: '\(key)' })).value;")
    }

    private func texts() throws -> Any {
        (try JSONSerialization.jsonObject(with: Data(try file("t42-vectors.json").utf8)) as! Section)["values"]!
    }

    /// Digests of what is stored under the names of `__t49.entries`.
    private func entries(_ portal: Opened) async throws -> Section {
        try await portal.page.run("""
            \(client)
            const digests = [];
            for (const [key] of __t49.entries(texts)) {
              const { value } = await client.call('storage.get', { key });
              digests.push(value === null ? null : await __t41.digest(Object.is(value, -0) ? '-0' : JSON.stringify(value)));
            }
            return digests;
            """, ["texts": try texts()])
    }

    /// Page code: asks the service of the fixture with the cookies of the app.
    private var request: String {
        "const request = (step) => client.call('http.request', "
            + "{ url: '\(site)/shop/?case=T50&step=' + step, method: 'GET', credentials: 'include' });"
    }
}
