/// Starts one call of `http.*` or `cookies.*` for one mini app (SPEC §6.5). The bridge
/// library has these methods, not the host app. What `ProfileProvider` says about a call
/// holds here too: it starts its work and returns at once.
///
/// - Parameters:
///   - parameters: JSON text, as the kernel has prepared it.
///   - body: the body of a request, if it has one. It can be long, so it is not a part of the JSON text.
///   - isCurrent: says on any thread whether the document that asked is still there. Work
///     that has not begun by its end must not begin (SPEC §5.2).
///   - answer: takes the outcome once and on any thread, as `createNativeProviders` of the
///     shared bundle reads it, or nil if the call failed.
public typealias HostService = @Sendable (
    _ method: String, _ parameters: String, _ body: String?,
    _ isCurrent: @escaping @Sendable () -> Bool, _ answer: @escaping @Sendable (String?) -> Void
) -> Void
