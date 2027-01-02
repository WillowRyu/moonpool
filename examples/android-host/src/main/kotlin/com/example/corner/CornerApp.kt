package com.example.corner

import android.app.Application
import android.content.Context

/** What lives as long as the process. */
class CornerApp : Application() {
    val shop by lazy { Shop(this) }
    val miniApps by lazy { MiniApps(this) }

    /** The next user must find nothing of this one open, wherever it is. */
    fun signOut() {
        miniApps.places.toList().forEach { it.show(null) }
        shop.signOut()
    }
}

val Context.corner get() = applicationContext as CornerApp
