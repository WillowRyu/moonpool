import Foundation
import os

// For check_t50_sessions.py, which compiles this together with the library: the native session of one app on the real
// files of this computer, over several processes. Every case has a directory of its own, and a new `Host` stands
// for a new process. The cases are those of native/android/check_sessions.kt.

private let app = "com.example.app"
private let site = ServiceURL("https://shop.example/a/b")!
private let day = 86_400

@MainActor private var publicSuffixes: PublicSuffixList!
@MainActor private var failures: [String] = []
@MainActor private var checks = 0

@MainActor
private func expect<Value: Equatable>(_ expected: Value, _ actual: Value, _ what: String) {
    checks += 1
    if expected != actual { failures.append("\(what): expected \(expected), got \(actual)") }
}

private struct NeverHappened: Error { let what: String }

/// Without an end, a defect would keep the whole check waiting instead of failing it.
@MainActor
private func wait(until what: String, _ isSo: () async -> Bool) async throws {
    let end = ContinuousClock.now + .seconds(10)
    while !(await isSo()) {
        guard ContinuousClock.now < end else { throw NeverHappened(what: what) }
        try await Task.sleep(for: .milliseconds(1))
    }
}

extension CookieJar {
    /// As a response from `url` brings them.
    fileprivate mutating func receive(_ fields: String, from url: ServiceURL, _ publicSuffixes: PublicSuffixList, now: Int) {
        for cookies in CookieJar.read(fields, from: url, publicSuffixes, now: now) { receive(cookies, now: now) }
    }
}

extension NativeSession {
    /// A call that needs nothing but the cookies and the time.
    fileprivate func onCookies(answer: @escaping Answer, _ step: @escaping @Sendable (inout CookieJar, Int) -> String) -> ServiceCall {
        onCookies({ () }, answer: answer, outcome: { [$0] }) { _, jar, now in step(&jar, now) }
    }
}

/// A call, and what has become of it.
private final class Call: Sendable {
    private final class Token: Sendable {}

    private let state = OSAllocatedUnfairLock<(answers: [[String]?], ends: Int)>(initialState: ([], 0))
    private let call: ServiceCall?
    private weak let token: Token?

    init(_ make: (@escaping NativeSession.Answer) -> ServiceCall?) {
        let token = Token()
        self.token = token
        call = make { [state] answer in withExtendedLifetime(token) { state.withLock { $0.answers.append(answer) } } }
    }

    var answers: [[String]?] { state.withLock { $0.answers } }
    var ends: Int { state.withLock { $0.ends } }

    /// Without work it has had its answer at once.
    var hasWork: Bool { call != nil }

    /// Whether anybody can still answer it.
    var isExpected: Bool { token != nil }

    func begin(atEnd: @escaping @Sendable () -> Void = {}) {
        call?.begin { [state] in
            state.withLock { $0.ends += 1 }
            atEnd()
        }
    }

    func drop() { call?.drop() }

    /// Lets the call begin, as if it were the only one.
    @MainActor
    func result() async throws -> [String]? {
        begin()
        try await wait(until: "a call has its answer and its end") { answers.count == 1 && (ends == 1 || !hasWork) }
        return answers[0]
    }
}

@MainActor
private struct Host {
    let directory: URL
    let session: NativeSession
    let list = publicSuffixes!

    init(_ directory: URL, now: Int = 1_000_000) {
        self.directory = directory
        session = NativeSessions(directory: directory) { now }.of(app)
    }

    static func loaded(_ directory: URL, now: Int = 1_000_000) async -> Host {
        let host = Host(directory, now: now)
        await host.session.load()
        return host
    }

    /// Lets the call begin at once, as if it were the only one.
    private func outcome(_ make: (@escaping NativeSession.Answer) -> ServiceCall?) async -> [String] {
        await withCheckedContinuation { continuation in make { continuation.resume(returning: $0!) }?.begin {} }
    }

    func onCookies(_ step: @escaping @Sendable (inout CookieJar, Int) -> String) async -> [String] {
        await outcome { session.onCookies(answer: $0, step) }
    }

    @discardableResult
    func receive(_ fields: String..., from url: ServiceURL = site) async -> [String] {
        await onCookies { jar, now in
            for field in fields { jar.receive(field, from: url, list, now: now) }
            return "ok"
        }
    }

    /// What the mini app has of this session.
    func services(_ origin: String = "https://shop.example") -> NativeServices {
        NativeServices(session: session, origins: ServiceOrigins([origin])!)
    }

    /// As the kernel passes it on for a mini app.
    func set(_ name: String, _ value: String = "1", path: String = "/", maxAge: Int? = nil) async -> [String] {
        var params: [String: Any] = ["url": "https://shop.example/a/b", "name": name, "path": path, "value": value]
        params["maxAge"] = maxAge
        let text = String(decoding: try! JSONSerialization.data(withJSONObject: params), as: UTF8.self)
        return await outcome { services().take("cookies.set", text, body: nil, isCurrent: { true }, answer: $0) }
    }

    /// What a request would carry, or the outcome without a session.
    func header() async -> String { await onCookies { jar, now in "[\(jar.header(for: site, now: now))]" }[0] }

    /// The outcome that `header` is without a session.
    let lost = Outcome.sessionReset[0]

    /// A request that is never sent: when its turn comes its document has ended. `asked` hears of that moment.
    func request(_ asked: @escaping @Sendable () -> Void = {}) -> Call {
        Call { answer in
            session.request(isCurrent: { asked(); return false }, answer: answer) {
                ServiceRequest(url: site, method: "GET", headers: [:], body: nil, usesCookies: true)
            }
        }
    }

    /// Takes the cookie in `field`.
    func change(_ field: String) -> Call {
        Call { answer in
            session.onCookies(answer: answer) { [list] jar, now in
                jar.receive(field, from: site, list, now: now)
                return "ok"
            }
        }
    }

    func entries() async -> [Cookie] {
        let all = OSAllocatedUnfairLock<[Cookie]>(initialState: [])
        _ = await onCookies { jar, _ in
            let entries = jar.entries
            all.withLock { $0 = entries }
            return "ok"
        }
        return all.withLock { $0 }
    }

    /// The names of the cookies, without those that `other` has too.
    func cookieNames(without other: Host? = nil) async -> Set<String> {
        let names = Set(await entries().map(\.identity.name))
        guard let other else { return names }
        return names.subtracting(await other.entries().map(\.identity.name))
    }

    func reset() async -> [String] { await outcome(session.reset) }

    func eraseFails() async -> Bool {
        do {
            try await session.erase()
            return false
        } catch {
            return true
        }
    }

    /// Does not wait for the file as a call does.
    func isWithoutSession() async -> Bool {
        let isMissing = OSAllocatedUnfairLock(initialState: true)
        session.onCookies(answer: { _ in }) { _, _ in
            isMissing.withLock { $0 = false }
            return "ok"
        }.begin {}
        return isMissing.withLock { $0 }
    }

    var file: URL { directory.appending(path: SessionFile.name(app)) }
    var names: [String] { ((try? FileManager.default.contentsOfDirectory(atPath: directory.path)) ?? []).sorted() }
    var text: String { (try? String(contentsOf: file, encoding: .utf8)) ?? "no text" }

    /// Nothing can take the place of this one or delete it.
    func block() throws {
        try? FileManager.default.removeItem(at: file)
        try FileManager.default.createDirectory(at: file.appending(path: "something"), withIntermediateDirectories: true)
    }

    func unblock() throws { try FileManager.default.removeItem(at: file) }
}

private func protect(_ directory: URL, _ isProtected: Bool) { chmod(directory.path, isProtected ? 0o500 : 0o700) }

@MainActor
private let cases: KeyValuePairs<String, @MainActor (URL) async throws -> Void> = [
    "cookies with an expiry are there again, exactly": { directory in
        let first = await Host.loaded(directory)
        await first.receive(
            "sid=secret; Path=/; Secure; HttpOnly; Max-Age=600", "theme=dark; Path=/a; Max-Age=700; SameSite=Lax",
            "wide=1; Domain=shop.example; Path=/; Max-Age=800; SameSite=None; Secure", "here=1; Path=/",
            "s=; Max-Age=900; SameSite=Strict"
        )
        let lasting = await first.entries().filter { $0.expiry != nil }
        expect(4, lasting.count, "cookies with an expiry")
        let next = await Host.loaded(directory)
        expect(lasting, await next.entries(), "every attribute, and the order")
        // `s` has the path of the page, /a, and came after `theme`.
        expect("[theme=dark; s=; sid=secret; wide=1]", await next.header(), "the header of the next process")
        expect([next.file.lastPathComponent], next.names, "files")
        expect(true, try directory.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup, "out of backups")
    },
    "an answer comes after the write": { directory in
        let host = await Host.loaded(directory)
        for number in 1...100 {
            await host.receive("n=\(number); Max-Age=600")
            expect(true, host.text.contains("\"value\":\"\(number)\""), "answer \(number)")
        }
    },
    "what is read has been written": { directory in
        let host = await Host.loaded(directory)
        let file = host.file
        for number in 1...100 {
            // The reading does not wait for the answer to the change.
            let text = await withCheckedContinuation { continuation in
                host.session.onCookies(answer: { _ in }) { [list = host.list] jar, now in
                    jar.receive("n=\(number); Max-Age=600", from: site, list, now: now)
                    return "ok"
                }.begin {}
                host.session.onCookies(answer: { seen in
                    continuation.resume(returning: "\(seen![0]) \((try? String(contentsOf: file, encoding: .utf8)) ?? "no file")")
                }) { jar, now in jar.header(for: site, now: now) }.begin {}
            }
            expect(true, text.hasPrefix("n=\(number) ") && text.contains("\"value\":\"\(number)\""), "answer \(number)")
        }
    },
    "a change is on the medium before its answer": { directory in
        let host = await Host.loaded(directory.appending(path: "cookies"))
        let directories = System.flushes(of: .directory)
        await host.receive("n=0; Max-Age=600")
        // The first file is in a new directory.
        expect(3, System.flushes(of: .directory) - directories, "directories for the first file")
        for number in 1...20 {
            let before = (System.flushes(of: .next), System.flushes(of: .directory))
            if number.isMultiple(of: 5) { _ = await host.reset() } else { await host.receive("n=\(number); Max-Age=600") }
            expect(number.isMultiple(of: 5) ? 0 : 1, System.flushes(of: .next) - before.0, "files for change \(number)")
            expect(1, System.flushes(of: .directory) - before.1, "directories for change \(number)")
        }
        System.failFlushes(with: ENOTSUP)
        await host.receive("n=other; Max-Age=600")
        System.failFlushes(with: nil)
        expect("[n=other]", await Host.loaded(host.directory).header(), "where the file system does not know that flush, another one has to do")
        System.failFlushes(with: EIO)
        expect(Outcome.sessionReset, await host.receive("n=lost; Max-Age=600"), "a change that the device does not write, and a deletion too")
        System.failFlushes(with: nil)
    },
    "a new directory needs only the one above it": { directory in
        // On a device nobody may read what is above the container of an app.
        let base = directory.appending(path: "above/base")
        try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        chmod(directory.appending(path: "above").path, 0o100)
        defer { chmod(directory.appending(path: "above").path, 0o700) }
        await Host.loaded(base.appending(path: "cookies")).receive("n=1; Max-Age=600")
        expect("[n=1]", await Host.loaded(base.appending(path: "cookies")).header(), "the next process")
    },
    "changes at the same time are all kept": { directory in
        let host = await Host.loaded(directory)
        await withTaskGroup { group in
            for of in 0..<8 {
                group.addTask { for number in 0...20 { await host.receive("n\(of)-\(number)=1; Max-Age=600") } }
            }
        }
        expect(8 * 21, await host.entries().count, "cookies")
        expect(await host.entries(), await Host.loaded(directory).entries(), "in the next process")
    },
    "changes that nobody waits for share their writes": { directory in
        let host = await Host.loaded(directory)
        let alone = await ContinuousClock().measure { for number in 0..<20 { await host.receive("n=a\(number); Max-Age=600") } } / 20
        let together = await ContinuousClock().measure {
            await withCheckedContinuation { continuation in
                for number in 0..<2_000 {
                    host.session.onCookies(answer: { _ in if number == 1_999 { continuation.resume() } }) { jar, now in
                        jar.receive("n=b\(number); Max-Age=600", from: site, host.list, now: now)
                        return "ok"
                    }.begin {}
                }
            }
        }
        expect(true, together < alone * 500, "2000 changes take less than 500 writes")
        expect(true, host.text.contains("\"value\":\"b1999\""), "the last one")
    },
    "a cookie that ends with the process ends one of the file": { directory in
        let host = await Host.loaded(directory)
        await host.receive("sid=old; Path=/; Max-Age=600", "kept=1; Path=/; Max-Age=600")
        await host.receive("sid=new; Path=/")
        expect("[sid=new; kept=1]", await host.header(), "this process")
        expect("[kept=1]", await Host.loaded(directory).header(), "the next process")
        await host.receive("kept=; Path=/; Max-Age=0")
        expect("[]", await Host.loaded(directory).header(), "after the deletion of the other")
    },
    "an expiry counts from the first process on": { directory in
        await Host.loaded(directory).receive("a=1; Max-Age=600", "b=1; Max-Age=\(day)")
        expect("[a=1; b=1]", await Host.loaded(directory, now: 1_000_599).header(), "a second before")
        expect("[b=1]", await Host.loaded(directory, now: 1_000_600).header(), "at the time")
        expect("[]", await Host.loaded(directory, now: 1_000_000 + day).header(), "after both")
    },
    "a reset deletes the file": { directory in
        let host = await Host.loaded(directory)
        await host.receive("sid=secret; Max-Age=600")
        expect(Outcome.done, await host.reset(), "the reset")
        expect([], host.names, "files")
        expect("[]", await host.header(), "this process")
        await host.receive("sid=next; Max-Age=600")
        expect("[sid=next]", await Host.loaded(directory).header(), "the next session is kept")
    },
    "a change right after a reset is kept": { directory in
        let host = await Host.loaded(directory)
        for number in 0..<100 {
            async let old = host.receive("old=\(number); Max-Age=600")
            async let reset = host.reset()
            async let new = host.receive("new=\(number); Max-Age=600")
            _ = await (old, reset, new)
            expect(await host.header(), await Host.loaded(directory).header(), "round \(number)")
        }
    },
    "nothing is answered before the file has been read": { directory in
        await Host.loaded(directory).receive("sid=secret; Max-Age=600")
        let next = Host(directory)
        expect(next.lost, await next.header(), "before")
        await next.session.load()
        expect("[sid=secret]", await next.header(), "after")
    },
    "a reset or an erasing wins over a reading that has begun": { directory in
        for number in 1...20 {
            await Host.loaded(directory).receive("sid=secret; Max-Age=600")
            let host = Host(directory)
            System.holdReadings(true)
            async let reading: Void = host.session.load()
            // Before `reading` is awaited at the end of this scope, also if the case fails.
            defer { System.holdReadings(false) }
            try await wait(until: "the reading has begun") { System.hasHeldReading }
            let end = Task { number.isMultiple(of: 2) ? await host.reset() : await host.eraseFails() ? ["fails"] : Outcome.done }
            // The session starts anew at once, and answers when the old file is gone.
            try await wait(until: "a new session is there") { await !host.isWithoutSession() }
            System.holdReadings(false)
            await reading
            expect(Outcome.done, await end.value, "the end of the old session")
            expect("[]", await host.header(), "this process")
            expect("[]", await Host.loaded(directory).header(), "the next process")
        }
    },
    "a file that could not be read for a moment is read later": { directory in
        await Host.loaded(directory).receive("sid=secret; Max-Age=600")
        let host = Host(directory)
        chmod(host.file.path, 0)
        await host.session.load()
        expect(host.lost, await host.header(), "a call")
        chmod(host.file.path, 0o600)
        expect(host.lost, await host.header(), "a call later")
        await host.session.load()
        expect("[sid=secret]", await host.header(), "after the next opening")
        await host.receive("sid=next; Max-Age=600")
        await host.session.load()
        expect("[sid=next]", await host.header(), "another one reads nothing any more")
    },
    "what a process leaves in the middle of a write is not taken": { directory in
        let host = await Host.loaded(directory)
        await host.receive("sid=whole; Max-Age=600")
        let half = host.text.replacingOccurrences(of: "whole", with: "half").dropLast(9)
        try Data(half.utf8).write(to: directory.appending(path: host.file.lastPathComponent + ".next"))
        let next = await Host.loaded(directory)
        expect("[sid=whole]", await next.header(), "the old file")
        expect([next.file.lastPathComponent], next.names, "files")
    },
    "a file that cannot be read gives no session": { directory in
        let writer = await Host.loaded(directory)
        await writer.receive("sid=secret; Max-Age=600")
        let good = writer.text
        let damages: KeyValuePairs = [
            "empty": "", "cut": String(good.dropLast(10)),
            "other version": good.replacingOccurrences(of: "\"version\":1", with: "\"version\":2"), "no list": "{\"version\":1}",
            "strange value": good.replacingOccurrences(of: "byDefault", with: "never"),
            "no expiry": good.replacingOccurrences(of: "\"expiry\"", with: "\"expired\""),
            "too long": good + String(repeating: " ", count: 1 << 20),
        ]
        for (what, text) in damages {
            expect(true, text != good, "\(what) differs")
            try Data(text.utf8).write(to: writer.file)
            let host = await Host.loaded(directory)
            expect(host.lost, await host.header(), "\(what): a call")
            expect(Outcome.sessionReset, await host.receive("a=1; Max-Age=600"), "\(what): another")
            expect(text, host.text, "\(what): the file")
            if what == "cut" {
                expect(false, await host.eraseFails(), "\(what): an erasing")
            } else {
                expect(Outcome.done, await host.reset(), "\(what): a reset")
            }
            expect("[]", await host.header(), "\(what): the new session")
            expect([], host.names, "\(what): files")
        }
    },
    "the cookies of an earlier process count, and go before all that were used since": { directory in
        let first = await Host.loaded(directory)
        await first.receive("used=1; Path=/a; Max-Age=600, unused=1; Path=/x; Max-Age=600, next=1; Path=/x; Max-Age=600")
        await first.receive((0..<177).map { "n\($0)=1; Path=/x; Max-Age=600" }.joined(separator: ", "))
        // The order of use is not in the file, so this changes nothing for the next process.
        expect("[used=1]", await first.header(), "a request of the first process")
        let second = await Host.loaded(directory)
        expect(180, await second.entries().count, "cookies in the second process")
        expect("[used=1]", await second.header(), "a request of the second process")
        await second.receive("new=1; Path=/x; Max-Age=600")
        expect(["unused"], await first.cookieNames(without: second), "the one that goes")
        let third = await Host.loaded(directory)
        expect(await second.entries(), await third.entries(), "cookies in the third process")
        await third.receive("newer=1; Path=/x; Max-Age=600")
        expect(["used"], await second.cookieNames(without: third), "the one that goes without a request")
    },
    "a mini app hears why its cookie was not stored": { directory in
        let host = await Host.loaded(directory)
        await host.receive((0..<180).map { "n\($0)=1; Path=/; HttpOnly" }.joined(separator: ", "))
        expect(Outcome.storageFull, await host.set("new"), "a new one among protected ones")
        expect(Outcome.denied, await host.set("n7"), "one that would replace a protected one")
        expect(180, await host.entries().count, "cookies")
        await host.receive("n8=; Path=/; Max-Age=0")
        expect(Outcome.done, await host.set("new"), "a new one that has a place")
        expect(Outcome.done, await host.set("newer"), "a new one that takes the place of its own")
        expect(["newer"], await host.cookieNames().subtracting((0..<180).map { "n\($0)" }), "its cookies")
        expect(Outcome.done, await host.reset(), "a reset")
        await host.receive((0..<179).map { "m\($0)=1; Path=/; HttpOnly" }.joined(separator: ", "))
        expect(Outcome.done, await host.set("new"), "the last place after it")
        expect(180, await host.entries().count, "cookies after it")
    },
    "what a jar remembers of their use does not grow with every request": { _ in
        var jar = CookieJar()
        jar.receive("a=1, b=1, c=1", from: site, publicSuffixes, now: 0)
        for _ in 0..<1_000 { _ = jar.header(for: site, now: 0) }
        let places = Mirror(reflecting: jar).descendant("all", "identities") as? [CookieIdentity?]
        expect(true, (3...7).contains(places?.count ?? 0), "\(places?.count ?? 0) places for three cookies")
    },
    "cookies that do not fit last as long as the process": { directory in
        let host = await Host.loaded(directory)
        await host.receive("sid=old; Path=/; Max-Age=600")
        // More than a domain may have would go by themselves.
        let others = [ServiceURL("https://s0.shop.example/a/b")!, ServiceURL("https://s1.shop.example/a/b")!]
        for number in 0..<300 {
            await host.receive("n\(number)=\(String(repeating: "x", count: 4000)); Max-Age=600", from: others[number % 2])
        }
        expect(301, await host.entries().count, "cookies in this process")
        expect([], await Host.loaded(directory).entries(), "the next process")
        for number in 0..<100 { await host.receive("n\(number)=; Max-Age=0", from: others[number % 2]) }
        expect(await host.entries(), await Host.loaded(directory).entries(), "once they fit again")
    },
    "a mini app cannot take a protected cookie off the device": { directory in
        let host = await Host.loaded(directory)
        await host.receive("sid=secret; Path=/; HttpOnly; Max-Age=600")
        // All that the jar takes, which is too long for a file.
        let (value, path) = (String(repeating: "x", count: 4000), "/" + String(repeating: "\"", count: 1000))
        for number in 1...200 { expect(Outcome.done, await host.set("n\(number)", value, path: path, maxAge: 600), "cookie \(number)") }
        expect(180, await host.cookieNames().count, "in this process")
        expect(["sid"], await Host.loaded(directory).cookieNames(), "in the next one")
        for cookie in await host.entries() where !cookie.isHTTPOnly {
            _ = await host.onCookies { jar, now in "\(jar.delete(cookie.identity, now: now))" }
        }
        expect(Outcome.done, await host.set("last", maxAge: 600), "a later one")
        expect(["sid", "last"], await Host.loaded(directory).cookieNames(), "once they fit again")
    },
    "protected cookies that are too long for a file last as long as the process": { directory in
        let host = await Host.loaded(directory)
        await host.receive("sid=secret; Path=/; HttpOnly; Max-Age=600")
        let (value, path) = (String(repeating: "x", count: 4000), String(repeating: "p", count: 8000))
        for number in 1...100 {
            await host.receive("n\(number)=\(value); HttpOnly; Max-Age=600", from: ServiceURL("https://a.shop.example/\(path)/")!)
        }
        expect([], host.names, "files")
        expect([], await Host.loaded(directory).entries(), "the next process")
    },
    "without a place to write the cookies last as long as the process": { directory in
        protect(directory, true)
        let host = await Host.loaded(directory.appending(path: "none"))
        expect(["ok"], await host.receive("sid=1; Max-Age=600"), "the answer")
        expect("[sid=1]", await host.header(), "this process")
        protect(directory, false)
        await host.receive("more=1; Max-Age=600")
        expect("[sid=1; more=1]", await Host.loaded(directory.appending(path: "none")).header(), "the next process once there is one")
    },
    "a file that cannot be replaced or deleted ends the session": { directory in
        let host = await Host.loaded(directory)
        try host.block()
        let before = host.names
        expect(Outcome.sessionReset, await host.receive("a=1; Max-Age=600"), "the call that would change it")
        expect([before[0], before[0] + ".ended"], host.names, "the mark")
        expect(host.lost, await host.header(), "the next call")
        try host.unblock()
        expect(Outcome.sessionReset, await host.reset(), "a reset, although it could succeed now")
        expect(host.lost, await host.header(), "and a call after it")
    },
    "a reset that cannot delete the file leaves a mark": { directory in
        let host = await Host.loaded(directory)
        await host.receive("sid=secret; Max-Age=600")
        let old = host.text
        try host.block()
        expect(Outcome.sessionReset, await host.reset(), "the reset")
        expect(host.lost, await host.header(), "a call")
        // The same file is back, as if only its deletion had failed.
        try host.unblock()
        try Data(old.utf8).write(to: host.file)
        let next = await Host.loaded(directory)
        expect("[]", await next.header(), "the next process starts empty")
        expect([], next.names, "files")
    },
    "a deletion that still fails gives no session to the next process": { directory in
        let host = await Host.loaded(directory)
        try host.block()
        _ = await host.reset()
        let next = await Host.loaded(directory)
        expect(next.lost, await next.header(), "the next process")
        try next.unblock()
        expect(Outcome.done, await next.reset(), "a reset there")
        expect("[]", await next.header(), "and its session")
        expect([], next.names, "files")
    },
    "a call does nothing before it begins": { directory in
        let host = await Host.loaded(directory)
        let waiting = host.change("a=1; Max-Age=600"), reset = Call(host.session.reset)
        await host.receive("sid=1; Max-Age=600")
        expect("[sid=1]", await host.header(), "before both")
        expect([], waiting.answers + reset.answers, "answers")
        expect(["ok"], try await waiting.result(), "the change")
        expect(["a", "sid"], await host.cookieNames(), "after it")
        expect(Outcome.done, try await reset.result(), "the reset")
        expect("[]", await host.header(), "after both")
    },
    "a change has ended once it is on the device": { directory in
        let host = await Host.loaded(directory)
        let file = host.file
        for number in 1...50 {
            let call = host.change("n=\(number); Max-Age=600")
            let (answers, text) = await withCheckedContinuation { continuation in
                call.begin { continuation.resume(returning: (call.answers, (try? String(contentsOf: file, encoding: .utf8)) ?? "")) }
            }
            expect([["ok"]], answers, "answers to change \(number)")
            expect(true, text.contains("\"value\":\"\(number)\""), "change \(number)")
        }
        let isThere = await withCheckedContinuation { continuation in
            Call(host.session.reset).begin { continuation.resume(returning: FileManager.default.fileExists(atPath: file.path)) }
        }
        expect(false, isThere, "the file after the end of a reset")
    },
    "a reset answers the requests that wait, and they are never sent": { directory in
        let host = await Host.loaded(directory)
        let asked = OSAllocatedUnfairLock(initialState: 0)
        let waiting = (0..<3).map { _ in host.request { asked.withLock { $0 += 1 } } }
        expect(Outcome.done, await host.reset(), "the reset")
        expect([Outcome.sessionReset], waiting[0].answers, "the answer")
        // Their turn can come at the same moment as the reset.
        for request in waiting { expect(Outcome.sessionReset, try await request.result(), "the only answer") }
        expect(0, asked.withLock(\.self), "requests that were about to be sent")
        expect(Outcome.network, try await host.request { asked.withLock { $0 += 1 } }.result(), "a request of the new session")
        expect(1, asked.withLock(\.self), "and it alone was about to be sent")
    },
    "a request ends with its work and not with a reset": { directory in
        let host = await Host.loaded(directory)
        let hasBegun = OSAllocatedUnfairLock(initialState: 0), goOn = DispatchSemaphore(value: 0)
        // As many as may be under way, and two that wait for them.
        let requests = (0..<8).map { _ in
            host.request {
                hasBegun.withLock { $0 += 1 }
                goOn.wait()
            }
        }
        for request in requests { request.begin() }
        try await wait(until: "six have begun") { hasBegun.withLock { $0 == 6 } }
        expect(0, requests.map(\.ends).reduce(0, +), "ends before")
        expect([], requests.flatMap(\.answers), "answers before")
        expect(Outcome.done, await host.reset(), "the reset")
        expect(Array(repeating: Outcome.sessionReset, count: 8), requests.flatMap(\.answers), "the answers")
        expect(2, requests.map(\.ends).reduce(0, +), "ends before the work of the others is done")
        for _ in 0..<6 { goOn.signal() }
        try await wait(until: "all have ended") { requests.allSatisfy { $0.ends == 1 } }
        expect(6, hasBegun.withLock(\.self), "requests that were about to be sent")
        // Their places are free again.
        for _ in 0..<7 { goOn.signal() }
        for number in 0..<7 {
            let next = host.request { hasBegun.withLock { $0 += 1 }; goOn.wait() }
            expect(Outcome.network, try await next.result(), "a later request \(number)")
        }
    },
    "requests are sent in the order of their beginning, six at a time": { directory in
        let host = await Host.loaded(directory)
        let order = OSAllocatedUnfairLock<[Int]>(initialState: []), goOn = DispatchSemaphore(value: 0)
        let requests = (0..<20).map { number in
            host.request {
                order.withLock { $0.append(number) }
                goOn.wait()
            }
        }
        for request in requests { request.begin() }
        for count in 6...20 {
            try await wait(until: "\(count) were sent") { order.withLock { $0.count == count } }
            goOn.signal()
        }
        for _ in 0..<5 { goOn.signal() }
        try await wait(until: "all have ended") { requests.allSatisfy { $0.ends == 1 } }
        expect(Array(0..<6), order.withLock { $0.prefix(6).sorted() }, "the first six")
        expect(Array(6..<20), order.withLock { Array($0.dropFirst(6)) }, "the others")
    },
    "the end of a document waits for no work on the cookies": { directory in
        let host = await Host.loaded(directory)
        let hasBegun = OSAllocatedUnfairLock(initialState: false), goOn = DispatchSemaphore(value: 0)
        let waiting = (0..<1_000).map { _ in host.request() }
        let busy = Call { answer in
            host.session.onCookies(answer: answer) { _, _ in
                hasBegun.withLock { $0 = true }
                goOn.wait()
                return "ok"
            }
        }
        let work = Task.detached { busy.begin() }
        try await wait(until: "work on the cookies") { hasBegun.withLock(\.self) }
        let hasEnded = OSAllocatedUnfairLock(initialState: false)
        let end = Task.detached {
            for request in waiting { request.drop() }
            hasEnded.withLock { $0 = true }
        }
        do { try await wait(until: "the end, while the work goes on") { hasEnded.withLock(\.self) } } catch { failures.append("\(error)") }
        goOn.signal()
        _ = await (work.value, end.value)
        try await wait(until: "the work has its answer") { busy.ends == 1 }
        expect(0, waiting.count(where: \.isExpected), "requests left")
        expect([], waiting.flatMap(\.answers), "answers")
    },
    "nothing is left of a request whose document has ended before its turn": { directory in
        let host = await Host.loaded(directory)
        let request = host.request()
        expect(true, request.isExpected, "a request that waits")
        request.drop()
        expect(false, request.isExpected, "after the end")
        expect(Outcome.done, await host.reset(), "a reset")
        expect([], request.answers, "no answer")
        let answered = host.request()
        _ = try await answered.result()
        expect(false, answered.isExpected, "one that was answered")
    },
    "without a session a request has its answer at once": { directory in
        let request = Host(directory).request()
        expect(false, request.hasWork, "work")
        expect([Outcome.sessionReset], request.answers, "the answer")
    },
    "only an erasing that succeeds ends the loss of a session": { directory in
        let host = await Host.loaded(directory)
        try host.block()
        _ = await host.reset()
        expect(true, await host.eraseFails(), "an erasing that cannot delete")
        expect(host.lost, await host.header(), "a call after it")
        try host.unblock()
        expect(false, await host.eraseFails(), "one that can")
        expect("[]", await host.header(), "the new session")
        await host.receive("a=1; Max-Age=600")
        expect("[a=1]", await Host.loaded(directory).header(), "the next process")
    },
]

@MainActor
@main
enum CheckSessions {
    static func main() async throws {
        setlinebuf(stdout)
        publicSuffixes = PublicSuffixList(try Data(contentsOf: URL(filePath: CommandLine.arguments[1])))
        for (number, (name, run)) in cases.enumerated() {
            let directory = URL(filePath: CommandLine.arguments[2]).appending(path: "\(number)")
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            let before = failures.count
            do { try await run(directory) } catch { failures.append("stopped: \(error)") }
            print((failures.count == before ? "ok      " : "FAILED  ") + name)
            for failure in failures.dropFirst(before) { print("          \(failure)") }
        }
        print("\(cases.count) cases, \(checks) checks, \(failures.count) failed")
        if !failures.isEmpty { exit(1) }
    }
}
