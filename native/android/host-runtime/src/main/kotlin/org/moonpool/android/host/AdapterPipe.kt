package org.moonpool.android.host

import android.annotation.SuppressLint
import android.content.res.AssetFileDescriptor
import android.os.ParcelFileDescriptor
import androidx.javascriptengine.JavaScriptIsolate
import com.google.common.util.concurrent.ListenableFuture
import java.io.IOException
import java.util.concurrent.SynchronousQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit

/**
 * Evaluates [call], which the engine reads from a pipe while it is written. Given as a string, the library would copy
 * the whole script first. Throws an [IOException] if there is no pipe to be had, and otherwise as the library does.
 */
// MoonpoolHostEngine.connect refuses a sandbox without JS_FEATURE_EVALUATE_FROM_FD.
@SuppressLint("RequiresFeature")
internal fun JavaScriptIsolate.evaluate(call: AdapterCall): ListenableFuture<String> {
    val (from, to) = ParcelFileDescriptor.createPipe()
    WRITERS.execute {
        try {
            ParcelFileDescriptor.AutoCloseOutputStream(to).use(call::writeTo)
        } catch (_: IOException) {
            // Nobody reads any more: the isolate has ended, and the evaluation says so.
        }
    }
    // The engine has its own copy of this descriptor as soon as the call returns.
    return AssetFileDescriptor(from, 0, call.length).use(::evaluateJavaScriptAsync)
}

/**
 * One thread for each script that is being written. An engine that does not read holds up no other runtime with that,
 * and not the end of its own either. They end when there is nothing to do.
 */
private val WRITERS =
    ThreadPoolExecutor(0, Int.MAX_VALUE, 5, TimeUnit.SECONDS, SynchronousQueue()) { Thread(it, "MoonpoolScript") }
