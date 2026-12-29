package org.moonpool.android.capacity

import android.os.Debug
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import java.util.concurrent.CountDownLatch
import kotlin.concurrent.thread
import org.json.JSONObject

private const val MIB = 1024.0 * 1024.0

/** Android ends an app whose Java heap is full, whatever else it holds. */
fun javaHeap() = Runtime.getRuntime().run { totalMemory() - freeMemory() } / MIB
fun mostJavaHeap() = Runtime.getRuntime().maxMemory() / MIB
fun nativeHeap() = Debug.getNativeHeapAllocatedSize() / MIB

/**
 * Watches the host app from threads of its own while something happens: its highest memory, and how long its main
 * thread was not there for anybody else. Begins and ends on the main thread.
 */
class Watch {
    private val main = Handler(Looper.getMainLooper())
    private val before = javaHeap()
    private val nativeBefore = nativeHeap()
    private val start = System.nanoTime()
    private val used = SystemClock.currentThreadTimeMillis()

    @Volatile private var isDone = false
    @Volatile private var highest = before
    @Volatile private var nativeHighest = nativeBefore
    @Volatile private var longest = 0.0

    init {
        thread {
            while (!isDone) {
                highest = maxOf(highest, javaHeap())
                nativeHighest = maxOf(nativeHighest, nativeHeap())
                Thread.sleep(1)
            }
        }
        thread {
            while (!isDone) {
                val asked = System.nanoTime()
                val turn = CountDownLatch(1)
                main.post(turn::countDown)
                turn.await()
                longest = maxOf(longest, (System.nanoTime() - asked) / 1e6)
                Thread.sleep(1)
            }
        }
    }

    fun end(): JSONObject {
        isDone = true
        return JSONObject().put("before", before).put("highest", maxOf(highest, javaHeap())).put("after", javaHeap()).put("most", mostJavaHeap())
            .put("nativeBefore", nativeBefore).put("nativeHighest", nativeHighest).put("milliseconds", (System.nanoTime() - start) / 1e6)
            .put("mainBusy", SystemClock.currentThreadTimeMillis() - used).put("mainLongest", longest)
    }
}
