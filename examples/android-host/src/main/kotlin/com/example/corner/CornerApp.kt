package com.example.corner

import android.app.Application
import android.content.Context
import android.content.Intent

/** Goes back to a screen that is open already, and closes those above it. */
private const val TO_WHAT_IS_THERE =
    Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP

/** What lives as long as the process. */
class CornerApp : Application() {
    val shop by lazy { Shop(this, onLoginEnded = ::signOut) }
    val miniApps by lazy { MiniApps(this) }

    /**
     * Because the user wants it, or because the login has ended by itself. Whoever comes next must find nothing of this one
     * open, wherever it is.
     */
    fun signOut() {
        miniApps.places.toList().forEach { it.show(null) }
        shop.signOut()
        // The first screen says it. While nobody looks at the app, Android 17 closes what is above that screen too, and leaves
        // the app where it is. Other versions have not been tried, so each screen also looks who is there when it comes back.
        startActivity(Intent(this, HomeActivity::class.java).addFlags(TO_WHAT_IS_THERE))
    }
}

val Context.corner get() = applicationContext as CornerApp
