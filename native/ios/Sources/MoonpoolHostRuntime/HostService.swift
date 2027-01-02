/// Takes one call of `http.*` or `cookies.*` for one mini app (SPEC §6.5), and begins no work for it yet. The bridge
/// library has these methods, not the host app. What `ProfileProvider` says about a call holds here too: nothing waits
/// for another thread.
///
/// - Parameters:
///   - parameters: JSON text, as the kernel has prepared it.
///   - body: the body of a request, if it has one. It can be long, so it is not a part of the JSON text.
///   - isCurrent: says on any thread whether the document that asked is still there. Work
///     that has not begun by its end must not begin (SPEC §5.2).
///   - answer: takes the outcome once and on any thread, as `createNativeProviders` of the shared bundle reads it, or nil
///     if the call failed: JSON text and, for an HTTP response, its body behind that. The outcome can be there before the
///     call begins: a reset of the app's session ends a request that waits.
/// - Returns: nil if the service has answered already, because it refuses the call.
public typealias HostService = @Sendable (
    _ method: String, _ parameters: String, _ body: String?,
    _ isCurrent: @escaping @Sendable () -> Bool, _ answer: @escaping @Sendable ([String]?) -> Void
) -> HostCall?

/// One call of a provider, for which no work has begun. It may have to wait until others have ended (SPEC §4.8.1).
public struct HostCall: Sendable {
    let begin: @Sendable (_ ended: @escaping @Sendable () -> Void) -> Void
    let drop: @Sendable () -> Void

    /// - Parameters:
    ///   - begin: starts the work and returns at once. Called once at most. It has to call `ended`, on any thread, when nothing
    ///     of that work goes on. This can be later than the answer, and until then the call takes up one of the Portal's
    ///     places.
    ///   - drop: called instead if the document that asked has ended first.
    public init(
        begin: @escaping @Sendable (_ ended: @escaping @Sendable () -> Void) -> Void, drop: @escaping @Sendable () -> Void = {}
    ) {
        self.begin = begin
        self.drop = drop
    }
}
