package org.moonpool.android.host

import java.util.concurrent.CompletableFuture
import java.util.concurrent.CompletionStage

/**
 * The methods `http.*` and `cookies.*` for one mini app (SPEC §6.5). The bridge library has them, not the host app.
 *
 * What [ProfileProvider] says about a call holds here too: nothing waits for another thread.
 */
fun interface HostService {
    /**
     * Takes one call with the parameters that the kernel has prepared, and begins no work for it yet. The [body] of a
     * request is not in [params], which are JSON text. [isCurrent] says, on any thread, whether the document that asked
     * is still there: work that has not begun by its end must not begin (SPEC §5.2).
     */
    fun take(method: String, params: CharSequence, body: CharSequence?, isCurrent: () -> Boolean): HostCall
}

/**
 * One call of a provider. It may have to wait until others have ended (SPEC §4.8.1).
 *
 * @param outcome the JSON text of the answer and, if it is an HTTP response, its body behind that. A body can be long,
 *   and written as JSON it would need its memory several times. [LongTexts] has a room for it. The outcome can be there
 *   before the call begins: the service refuses it, or a reset of the app's session ends a request that waits. If its
 *   document ends first, the runtime cancels it and never begins it.
 * @param begin starts the work, once at most. The stage completes, in whichever way, when nothing of that work goes on.
 *   This can be later than the [outcome], and until then the call takes up one of the Portal's places.
 */
class HostCall(val outcome: CompletableFuture<List<CharSequence>>, val begin: () -> CompletionStage<*>)
