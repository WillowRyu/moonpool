/// The right to open one Portal of an app for one account, from `PortalWeb.reserve` on. As long as it or its Portal
/// is there, the app does not open for another account. It ends with `close()`, or when nobody holds it any more.
@MainActor
public final class PortalReservation: Sendable {
    public let identity: MiniAppIdentity
    public let account: HostAccount
    let gate: StoreGate

    /// Why the app cannot be opened with it any more, or nil.
    public private(set) var refusal: Refusal?

    init(_ identity: MiniAppIdentity, for account: HostAccount, gate: StoreGate) {
        self.identity = identity
        self.account = account
        self.gate = gate
    }

    /// Gives the right up. A Portal that has been opened with it goes on.
    public func close() { end(.cancelled) }

    func end(_ refusal: Refusal) { if self.refusal == nil { self.refusal = refusal } }

    func check() throws(Refusal) { if let refusal { throw refusal } }

    /// What `work` says, or nil if that takes longer than `limit` or this has ended meanwhile. The work goes on then.
    func wait(for work: Task<Bool, Never>, _ limit: Duration) async -> Bool? {
        await inTime(limit, while: { self.refusal == nil }) { await work.value }
    }
}

/// What `work` returns, or nil if that takes longer than `limit` or nobody wants it any more. The work goes on then.
@MainActor
func inTime<Answer: Sendable>(
    _ limit: Duration, while isWanted: @escaping @MainActor () -> Bool = { true }, _ work: @escaping @MainActor () async -> Answer
) async -> Answer? {
    await withCheckedContinuation { continuation in
        var unanswered: CheckedContinuation<Answer?, Never>? = continuation
        func answer(_ result: Answer?) {
            unanswered?.resume(returning: result)
            unanswered = nil
        }
        let watch = Task {
            // In short steps, because time that a suspended app spends must not count.
            for _ in 0..<Int(limit / .milliseconds(100)) where isWanted() {
                guard (try? await Task.sleep(for: .milliseconds(100))) != nil else { return }
            }
            answer(nil)
        }
        Task {
            answer(await work())
            watch.cancel()
        }
    }
}
