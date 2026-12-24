package org.moonpool.android.host

import java.util.concurrent.CompletionStage

/**
 * The methods `http.*` and `cookies.*` for one mini app (SPEC §6.5). The bridge library has them, not the host app.
 *
 * What [ProfileProvider] says about a call holds here too: it starts its work and returns at once.
 */
fun interface HostService {
    /**
     * Starts one call with the parameters that the kernel has prepared. The stage has the outcome's text, as
     * `createNativeProviders` of the shared bundle reads it. [isCurrent] says, on any thread, whether the document
     * that asked is still there: work that has not begun by its end must not begin (SPEC §5.2).
     */
    fun start(method: String, params: String, isCurrent: () -> Boolean): CompletionStage<String>
}
