import Foundation
import os

/// The native sessions of the mini apps in this process (SPEC section 8.7).
public final class NativeSessions: Sendable {
    /// Those that every Portal of the process uses.
    public static let shared = NativeSessions()

    private let clock: @Sendable () -> Int
    private let clear: @Sendable (inout CookieJar) throws -> Void
    private let sessions = OSAllocatedUnfairLock<[String: NativeSession]>(initialState: [:])

    /// - Parameters:
    ///   - clock: the time in seconds since 1970.
    ///   - clear: empties a jar. A test may let it fail.
    public init(
        clock: @escaping @Sendable () -> Int = { Int(Date.now.timeIntervalSince1970) },
        clear: @escaping @Sendable (inout CookieJar) throws -> Void = { $0 = CookieJar() }
    ) {
        self.clock = clock
        self.clear = clear
    }

    /// The one session of the app, whichever Portal asks.
    public func of(_ miniAppId: String) -> NativeSession {
        sessions.withLock { sessions in
            if let session = sessions[miniAppId] { return session }
            let session = NativeSession(clock: clock, clear: clear)
            sessions[miniAppId] = session
            return session
        }
    }
}

/// One mini app's cookies and its requests in progress. All its Portals share them. A Portal
/// that closes leaves them as they are (SPEC section 6.5), and they last as long as the process.
public final class NativeSession: Sendable {
    /// Gets the text of an `Outcome` once, or nil if the call failed.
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

        /// The number of resets, or nil once a clear has failed: nothing may use what is left of the old session.
        var generation: Int? = 0
        var calls = 0

        /// By the numbers of their calls.
        var unanswered: [Int: Answer] = [:]
        var running = 0
        var waiting: ArraySlice<Call> = []
    }

    private let clock: @Sendable () -> Int
    private let clear: @Sendable (inout CookieJar) throws -> Void

    /// Requests are answered under this lock, so that none of the old session has a result after a reset.
    private let state = OSAllocatedUnfairLock(initialState: State())

    init(clock: @escaping @Sendable () -> Int, clear: @escaping @Sendable (inout CookieJar) throws -> Void) {
        self.clock = clock
        self.clear = clear
    }

    /// Runs `step` on the cookies at the present time, or answers that there is no session.
    func onCookies(_ step: @Sendable (inout CookieJar, _ now: Int) -> String) -> String {
        state.withLock { $0.generation == nil ? Outcome.sessionReset : step(&$0.jar, clock()) }
    }

    /// Ends the session and starts an empty one. Requests that wait are not sent any more. Those
    /// under way go on, as they may be what ends the session at the service, but they change no
    /// cookie. All of them are answered here.
    func reset() -> String {
        state.withLock { state in
            guard let ended = state.generation else { return Outcome.sessionReset }
            // The fence comes first, so a clear that fails leaves no session at all instead of the old one.
            state.generation = nil
            state.waiting = []
            for answer in state.unanswered.values { answer(Outcome.sessionReset) }
            state.unanswered = [:]
            do { try clear(&state.jar) } catch { return Outcome.sessionReset }
            state.generation = ended + 1
            return Outcome.done
        }
    }

    /// Sends `request` when its turn comes, unless its document has ended by then (`isCurrent`).
    func start(_ request: ServiceRequest, isCurrent: @escaping @Sendable () -> Bool, answer: @escaping Answer) {
        let begun = state.withLock { state -> Call? in
            guard let generation = state.generation else {
                answer(Outcome.sessionReset)
                return nil
            }
            state.calls += 1
            let call = Call(number: state.calls, generation: generation, request: request, isCurrent: isCurrent)
            state.unanswered[call.number] = answer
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
            let outcome = await run(call)
            next = state.withLock { state in
                // Nobody is left if a reset has answered already.
                state.unanswered.removeValue(forKey: call.number)?(outcome)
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
        return response.map(Outcome.result) ?? Outcome.network
    }

    /// Nil if the session in which the call began has ended.
    private func onCookies<Result: Sendable>(
        of call: Call, _ step: @Sendable (inout CookieJar, _ now: Int) -> Result
    ) -> Result? {
        state.withLock { $0.generation == call.generation ? step(&$0.jar, clock()) : nil }
    }
}

/// How a call ends, in the words of `createNativeProviders` in the shared bundle. The kernel makes the reply of it.
enum Outcome {
    static let invalidParams = #"{"kind":"invalidParams"}"#
    static let denied = #"{"kind":"denied"}"#
    static let network = #"{"kind":"network"}"#
    static let sessionReset = #"{"kind":"sessionReset"}"#
    static let done = result([String: String]())

    static func result(_ result: some Encodable) -> String {
        // Encoding fails only for numbers that JSON lacks, and these values have none.
        #"{"kind":"result","result":\#(String(decoding: try! JSONEncoder().encode(result), as: UTF8.self))}"#
    }
}
