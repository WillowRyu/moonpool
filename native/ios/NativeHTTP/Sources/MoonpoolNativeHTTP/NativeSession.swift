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
    /// Gets the text of an `Outcome` once, or nil if the call failed. It must not wait.
    typealias Answer = @Sendable (String?) -> Void

    /// At most so many requests of the app at a time, a provisional number like those of `ServiceExchange`.
    private static let maxRunning = 6

    private struct Call {
        let number: Int
        let generation: Int
        let request: ServiceRequest
        let isCurrent: @Sendable () -> Bool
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

        /// How much the keeper still has to do.
        var unfinished = 0
        var calls = 0

        /// By the numbers of their calls.
        var unanswered: [Int: Answer] = [:]
        var running = 0
        var waiting: ArraySlice<Call> = []

        mutating func begin() {
            generations += 1
            generation = generations
        }

        /// Nobody gets the old cookies any more, and whoever waits hears that the session has ended.
        mutating func end() {
            generation = nil
            jar = CookieJar()
            waiting = []
            for answer in unanswered.values { answer(Outcome.sessionReset) }
            unanswered = [:]
        }

        mutating func expect(_ answer: @escaping Answer) -> Int {
            calls += 1
            unanswered[calls] = answer
            return calls
        }
    }

    private let clock: @Sendable () -> Int

    /// Calls are answered under this lock, so that none of the old session has a result after a reset. The end of
    /// a Portal waits for a call that is just starting, so nobody waits for the device with it.
    private let state = OSAllocatedUnfairLock(initialState: State())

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
                keep(&state) { [self] in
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

    /// With the lock: `work` runs after everything that the file has to go through until now.
    private func keep(_ state: inout State, _ work: @escaping @Sendable () -> Void) {
        state.unfinished += 1
        keeper.async { [self] in
            work()
            self.state.withLock { $0.unfinished -= 1 }
        }
    }

    /// With the lock: sees to it that the file gets what has changed in the jar.
    private func save(_ state: inout State) {
        let now = state.jar.entries.filter { $0.expiry != nil }
        guard now != state.lasting else { return }
        state.lasting = now
        state.changes += 1
        keep(&state) { [self] in write() }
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
                state.end()
            }
            try? file.markEnded()
            return false
        }
    }

    /// Runs `step` on the cookies at the present time, or answers that there is no session.
    func onCookies(answer: @escaping Answer, _ step: @Sendable (inout CookieJar, _ now: Int) -> String) {
        state.withLock { state in
            guard state.generation != nil else { return answer(Outcome.sessionReset) }
            let outcome = step(&state.jar, clock())
            save(&state)
            guard state.unfinished > 0 else { return answer(outcome) }
            let call = state.expect(answer)
            keep(&state) { [self] in finish(call, outcome) }
        }
    }

    /// Answers a call. If its session has ended meanwhile, that has answered already.
    private func finish(_ call: Int, _ outcome: String?) {
        state.withLock { $0.unanswered.removeValue(forKey: call)?(outcome) }
    }

    /// Ends the session and starts an empty one. Requests that wait are not sent any more. Those
    /// under way go on, as they may be what ends the session at the service, but they change no
    /// cookie. All of them are answered here. `answer` comes once the old cookies are gone from the device too.
    func reset(answer: @escaping Answer) {
        state.withLock { state in
            guard !state.isLost else { return answer(Outcome.sessionReset) }
            startAnew(&state) { [self] deleted in
                answer(deleted && !self.state.withLock(\.isLost) ? Outcome.done : Outcome.sessionReset)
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
        state.end()
        if !state.isLost { state.begin() }
        state.lasting = []
        state.isLoaded = true
        keep(&state) { [self] in then(discard()) }
    }

    /// Sends `request` when its turn comes, unless its document has ended by then (`isCurrent`).
    func start(_ request: ServiceRequest, isCurrent: @escaping @Sendable () -> Bool, answer: @escaping Answer) {
        let begun = state.withLock { state -> Call? in
            guard let generation = state.generation else {
                answer(Outcome.sessionReset)
                return nil
            }
            let call = Call(number: state.expect(answer), generation: generation, request: request, isCurrent: isCurrent)
            guard state.running < Self.maxRunning else {
                state.waiting.append(call)
                return nil
            }
            state.running += 1
            return call
        }
        if let begun { Task { await work(begun) } }
    }

    /// Does one call after another, until none waits.
    private func work(_ first: Call) async {
        var next: Call? = first
        while let call = next {
            finish(call.number, await run(call))
            next = state.withLock { state in
                let next = state.waiting.popFirst()
                if next == nil { state.running -= 1 }
                return next
            }
        }
    }

    private func run(_ call: Call) async -> String? {
        // The jar needs the list. Nobody should wait for the file at the lock, so it is read before.
        guard let publicSuffixes = PublicSuffixList.packaged else { return nil }
        // SPEC section 5.2: nobody hears this answer. The first call waits some time for the list, so
        // this comes after it.
        guard call.isCurrent() else { return Outcome.network }
        let request = call.request
        guard let cookies = onCookies(of: call, { jar, now in
            request.usesCookies ? jar.header(for: request.url, now: now) : ""
        }) else { return Outcome.sessionReset }
        let response = await ServiceExchange.send(request, cookies: cookies) { [self] fields in
            onCookies(of: call) { jar, now -> Void in
                if request.usesCookies { jar.receive(fields, from: request.url, publicSuffixes, now: now) }
            } != nil
        }
        await saved()
        return response.map(Outcome.result) ?? Outcome.network
    }

    /// Nil if the session in which the call began has ended.
    private func onCookies<Result: Sendable>(
        of call: Call, _ step: @Sendable (inout CookieJar, _ now: Int) -> Result
    ) -> Result? {
        state.withLock { state in
            guard state.generation == call.generation else { return nil }
            defer { save(&state) }
            return step(&state.jar, clock())
        }
    }

    /// Returns once the device has everything that the jar has now.
    private func saved() async {
        await withCheckedContinuation { continuation in
            state.withLock { state in
                if state.unfinished == 0 { continuation.resume() } else { keep(&state) { continuation.resume() } }
            }
        }
    }
}

/// How a call ends, in the words of `createNativeProviders` in the shared bundle. The kernel makes the reply of it.
enum Outcome {
    static let invalidParams = #"{"kind":"invalidParams"}"#
    static let denied = #"{"kind":"denied"}"#
    static let network = #"{"kind":"network"}"#
    static let sessionReset = #"{"kind":"sessionReset"}"#
    static let storageFull = #"{"kind":"storageFull"}"#
    static let done = result([String: String]())

    static func result(_ result: some Encodable) -> String {
        // Encoding fails only for numbers that JSON lacks, and these values have none.
        #"{"kind":"result","result":\#(String(decoding: try! JSONEncoder().encode(result), as: UTF8.self))}"#
    }
}
