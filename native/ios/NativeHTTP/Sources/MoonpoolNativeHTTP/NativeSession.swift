import Foundation
import os

/// The native sessions of the mini apps in this process (SPEC section 8.7).
public final class NativeSessions: Sendable {
    /// Those that every Portal of the process uses.
    public static let shared = NativeSessions()

    private let directory: URL
    private let clock: @Sendable () -> Int
    private let sessions = OSAllocatedUnfairLock<[String: NativeSession]>(initialState: [:])

    /// - Parameters:
    ///   - directory: where their cookies with an expiry are kept for the next process, out of backups.
    ///   - clock: the time in seconds since 1970.
    public init(
        directory: URL = .applicationSupportDirectory.appending(path: "Moonpool/cookies"),
        clock: @escaping @Sendable () -> Int = { Int(Date.now.timeIntervalSince1970) }
    ) {
        self.directory = directory
        self.clock = clock
    }

    /// The one session of the app, whichever Portal asks. It answers nothing before `NativeSession.load`.
    public func of(_ miniAppId: String) -> NativeSession {
        sessions.withLock { sessions in
            if let session = sessions[miniAppId] { return session }
            let session = NativeSession(file: SessionFile(directory: directory, miniAppId: miniAppId), clock: clock)
            sessions[miniAppId] = session
            return session
        }
    }
}

/// One mini app's cookies and its requests in progress. All its Portals share them, and a Portal
/// that closes leaves them as they are (SPEC section 6.5). Cookies with an expiry are there again in the
/// next process (ADR 0054). A call that has changed one is answered once the change is on the device.
public final class NativeSession: Sendable {
    /// Gets the texts of an `Outcome` once, or nil if the call failed. It must not wait.
    typealias Answer = @Sendable ([String]?) -> Void

    /// At most so many requests of the app are under way at a time, whichever of its Portals asks.
    private static let maxRunning = 6

    /// A request whose work has begun, so it is sent as soon as there are not too many.
    private struct Call: Sendable {
        let number: Int
        let generation: Int
        let request: @Sendable () -> ServiceRequest?
        let isCurrent: @Sendable () -> Bool
        let ended: @Sendable () -> Void
    }

    private struct State {
        var jar = CookieJar()

        /// The number of the present session. Nil if there is none: nothing may use what is left of an old one.
        var generation: Int?
        var generations = 0

        /// A reset has failed, so there is no session until the process ends or the host app erases the data.
        var isLost = false

        /// Whether the file has been read, or does not have to be any more.
        var isLoaded = false

        /// The cookies that the file has once the keeper has nothing more to do, and how often they have changed.
        var lasting: [Cookie] = []
        var changes = 0
        var running = 0
        var waiting: [Call] = []

        mutating func begin() {
            generations += 1
            generation = generations
        }

        /// The request to send now, if there is one and not too many are under way.
        mutating func next() -> Call? {
            guard running < NativeSession.maxRunning, !waiting.isEmpty else { return nil }
            running += 1
            return waiting.removeFirst()
        }
    }

    /// What the present session has to answer, by the numbers of the calls.
    private struct Unanswered {
        var calls = 0
        var answers: [Int: Answer] = [:]
    }

    private let clock: @Sendable () -> Int

    /// The end of a Portal waits for a call that is just starting, so nobody waits for the device with this lock, or does
    /// anything long.
    private let state = OSAllocatedUnfairLock(initialState: State())

    /// Calls are answered under this lock, so that none of the old session has a result after a reset. The one above may
    /// be held too. They are two because the end of a document drops a thousand calls at once on the main thread, and
    /// none of them should wait for work on the cookies.
    private let unanswered = OSAllocatedUnfairLock(initialState: Unanswered())

    /// Everything that happens to the file, in order.
    private let keeper = DispatchQueue(label: "org.moonpool.cookies")

    /// Only the keeper uses it.
    private let file: SessionFile

    init(file: SessionFile, clock: @escaping @Sendable () -> Int) {
        self.file = file
        self.clock = clock
    }

    /// Reads the cookies that an earlier process has left. It never fails: a file that cannot be read is not an empty
    /// one, so there is no session until a later call can read it, or a reset or an erasing.
    public func load() async {
        await withCheckedContinuation { continuation in
            state.withLock { state in
                let mustRead = !state.isLoaded
                state.isLoaded = true
                keeper.async { [self] in
                    if mustRead { read() }
                    continuation.resume()
                }
            }
        }
    }

    private func read() {
        let left = try? file.read()
        state.withLock { state in
            // Nobody wants them any more if the session has started anew meanwhile.
            guard state.generations == 0 else { return }
            guard let left else { return state.isLoaded = false }
            state.jar = CookieJar(left)
            state.lasting = left
            state.begin()
        }
    }

    /// With the lock: sees to it that the file gets what has changed in the jar.
    private func save(_ state: inout State) {
        let now = state.jar.entries.filter { $0.expiry != nil }
        guard now != state.lasting else { return }
        state.lasting = now
        state.changes += 1
        keeper.async { [self] in write() }
    }

    private func write() {
        // One write is enough for all the changes that have come since, so an app cannot pile them up.
        let (cookies, change) = state.withLock { ($0.lasting, $0.changes) }
        guard change != file.change else { return }
        do {
            try file.write(cookies)
        } catch {
            // An old file must not come back. Until a write succeeds the cookies last as long as the process.
            _ = discard()
        }
        file.change = change
    }

    /// On the keeper: deletes the file. If that fails there is no session any more.
    private func discard() -> Bool {
        file.change = nil
        do {
            try file.delete()
            return true
        } catch {
            state.withLock { state in
                state.isLost = true
                end(&state)
            }
            try? file.markEnded()
            return false
        }
    }

    /// A call whose work is `step`, on the cookies and on what `read` makes, both as they are when it begins. Without a session
    /// its answer is that. What becomes of the step's result can take a while, so `outcome` makes it on the
    /// keeper, when the device has what the step has changed.
    func onCookies<Asked: Sendable, Found: Sendable>(
        _ read: @escaping @Sendable () -> Asked?, answer: @escaping Answer, outcome: @escaping @Sendable (Found) -> [String]?,
        _ step: @escaping @Sendable (Asked, inout CookieJar, _ now: Int) -> Found
    ) -> ServiceCall {
        ServiceCall { [self] ended in
            let asked = read()
            let refusal = state.withLock { state -> [String]?? in
                guard let asked else { return .some(nil) }
                guard state.generation != nil else { return Outcome.sessionReset }
                let found = step(asked, &state.jar, clock())
                save(&state)
                let call = expect(answer)
                keeper.async { [self] in
                    finish(call, outcome(found))
                    ended()
                }
                return nil
            }
            guard let refusal else { return }
            answer(refusal)
            ended()
        }
    }

    /// With the lock of the state: the end of its session answers the call too.
    private func expect(_ answer: @escaping Answer) -> Int {
        unanswered.withLock { unanswered in
            unanswered.calls += 1
            unanswered.answers[unanswered.calls] = answer
            return unanswered.calls
        }
    }

    /// Answers a call. If its session has ended meanwhile, that has answered already.
    private func finish(_ call: Int, _ outcome: [String]?) {
        unanswered.withLock { $0.answers.removeValue(forKey: call)?(outcome) }
    }

    /// With the lock: nobody gets the old cookies any more, and whoever waits hears that the session has ended.
    private func end(_ state: inout State) {
        state.generation = nil
        state.jar = CookieJar()
        unanswered.withLock { unanswered in
            for answer in unanswered.answers.values { answer(Outcome.sessionReset) }
            unanswered.answers = [:]
        }
        for call in state.waiting { call.ended() }
        state.waiting = []
    }

    /// Ends the session and starts an empty one. Requests that wait are not sent any more. Those
    /// under way go on, as they may be what ends the session at the service, but they change no
    /// cookie. All of them are answered here. `answer` comes once the old cookies are gone from the device too.
    func reset(answer: @escaping Answer) -> ServiceCall {
        ServiceCall { [self] ended in
            state.withLock { state in
                guard !state.isLost else {
                    answer(Outcome.sessionReset)
                    return ended()
                }
                startAnew(&state) { [self] deleted in
                    answer(deleted && !self.state.withLock(\.isLost) ? Outcome.done : Outcome.sessionReset)
                    ended()
                }
            }
        }
    }

    /// Like a reset, for the host app. It also ends what a reset cannot: a session that was lost. It fails if the
    /// old cookies are still on the device, and there is no session then.
    public func erase() async throws {
        let isErased = await withCheckedContinuation { continuation in
            state.withLock { state in
                startAnew(&state) { [self] deleted in
                    if deleted {
                        self.state.withLock { state in
                            if state.isLost { state.begin() }
                            state.isLost = false
                        }
                    }
                    continuation.resume(returning: deleted)
                }
            }
        }
        guard isErased else { throw CocoaError(.fileWriteUnknown) }
    }

    /// With the lock: the fence comes first, so if the rest fails there is no session instead of the old one.
    private func startAnew(_ state: inout State, then: @escaping @Sendable (_ deleted: Bool) -> Void) {
        end(&state)
        if !state.isLost { state.begin() }
        state.lasting = []
        state.isLoaded = true
        keeper.async { [self] in then(discard()) }
    }

    /// Sends what `make` returns when its turn comes, unless its document has ended by then (`isCurrent`). The call
    /// belongs to the session of this moment. So a reset answers it also while it waits, and it has ended when its work has.
    /// Nil if it has its answer already.
    func request(
        isCurrent: @escaping @Sendable () -> Bool, answer: @escaping Answer, _ make: @escaping @Sendable () -> ServiceRequest?
    ) -> ServiceCall? {
        let expected = state.withLock { state -> (number: Int, generation: Int)? in
            guard let generation = state.generation else { return nil }
            return (expect(answer), generation)
        }
        guard let (number, generation) = expected else {
            answer(Outcome.sessionReset)
            return nil
        }
        return ServiceCall(
            begin: { [self] ended in
                let call = Call(number: number, generation: generation, request: make, isCurrent: isCurrent, ended: ended)
                let next = state.withLock { state -> Call? in
                    guard state.generation == generation else {
                        ended()
                        return nil
                    }
                    state.waiting.append(call)
                    return state.next()
                }
                if let next { Task { await work(next) } }
            },
            drop: { [self] in unanswered.withLock { $0.answers[number] = nil } }
        )
    }

    private func work(_ call: Call) async {
        finish(call.number, await run(call))
        call.ended()
        let next = state.withLock { state in
            state.running -= 1
            return state.next()
        }
        if let next { Task { await work(next) } }
    }

    private func run(_ call: Call) async -> [String]? {
        // The jar needs the list. Nobody should wait for the file at the lock, so it is read before.
        guard let publicSuffixes = PublicSuffixList.packaged, let request = call.request() else { return nil }
        // SPEC section 5.2: nobody hears this answer. The first call waits some time for the list, so
        // this comes after it.
        guard call.isCurrent() else { return Outcome.network }
        let now = clock()
        guard let cookies = inSession(of: call, { state in
            request.usesCookies ? state.jar.header(for: request.url, now: now) : ""
        }) else { return Outcome.sessionReset }
        let response = await ServiceExchange.send(request, cookies: cookies) { [self] fields in
            receive(request.usesCookies ? fields : "", from: request.url, publicSuffixes, in: call)
        }
        await saved()
        return response.map(Outcome.response) ?? Outcome.network
    }

    /// SPEC section 6.5: the header of a response brings its cookies, also if the body fails afterwards. Says whether
    /// anybody still waits for the rest.
    private func receive(_ fields: String, from url: ServiceURL, _ publicSuffixes: PublicSuffixList, in call: Call) -> Bool {
        let now = clock()
        // A header can have tens of thousands of them. Reading those takes a while, so it is done without the lock.
        for cookies in CookieJar.read(fields, from: url, publicSuffixes, now: now) {
            guard inSession(of: call, { $0.jar.receive(cookies, now: now) }) != nil else { return false }
        }
        return inSession(of: call) { save(&$0) } != nil
    }

    /// Nil if the session in which the call began has ended.
    private func inSession<Result: Sendable>(of call: Call, _ step: @Sendable (inout State) -> Result) -> Result? {
        state.withLock { $0.generation == call.generation ? step(&$0) : nil }
    }

    /// Returns once the device has everything that this call has changed.
    private func saved() async {
        await withCheckedContinuation { continuation in keeper.async { continuation.resume() } }
    }
}

/// How a call ends, in the words of `createNativeProviders` in the shared bundle. The kernel makes the reply of it.
enum Outcome {
    static let invalidParams = [#"{"kind":"invalidParams"}"#]
    static let denied = [#"{"kind":"denied"}"#]
    static let network = [#"{"kind":"network"}"#]
    static let sessionReset = [#"{"kind":"sessionReset"}"#]
    static let storageFull = [#"{"kind":"storageFull"}"#]
    static let done = result("{}")

    /// SPEC section 4.8.1, in UTF-16 code units.
    private static let longestText = 4_194_304

    private struct ReadableCookie: Encodable {
        let name: String
        let value: String
        let domain: String
        let path: String
        let hostOnly: Bool
    }

    private static func result(_ json: String) -> [String] { [#"{"kind":"result","result":\#(json)}"#] }

    private static func json(_ value: some Encodable) -> String {
        // Encoding fails only for numbers that JSON lacks, and these values have none.
        String(decoding: try! JSONEncoder().encode(value), as: UTF8.self)
    }

    /// The result of `http.request`, with the body beside the JSON text.
    static func response(_ response: ServiceResponse) -> [String] { result(json(response)) + [response.bodyText] }

    /// The result of `cookies.get`. Nil if it is longer than a text may be: then there is no answer that the mini app could get.
    static func cookies(_ cookies: [Cookie]) -> [String]? {
        var list = ""
        for cookie in cookies {
            let identity = cookie.identity
            list += list.isEmpty ? "" : ","
            list += json(ReadableCookie(
                name: identity.name, value: cookie.value, domain: identity.domain, path: identity.path, hostOnly: identity.hostOnly
            ))
            // All of it is ASCII (C04 rule D1).
            guard list.utf8.count <= longestText else { return nil }
        }
        return result(#"{"cookies":[\#(list)]}"#)
    }
}
