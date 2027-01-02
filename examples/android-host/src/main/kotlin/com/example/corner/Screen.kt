package com.example.corner

import android.app.Activity
import android.view.ViewGroup
import android.view.WindowInsets.Type
import android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
import android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS

/**
 * Shows [layout] under the bars of the system, as Android 15 and later want it, and keeps what is in it away from them, from
 * the camera and from the keyboard.
 */
fun Activity.drawScreen(layout: Int) {
    @Suppress("DEPRECATION") // Android 12 to 14 still need it.
    window.setDecorFitsSystemWindows(false)
    setContentView(layout)
    val light = if (resources.configuration.isNightModeActive) 0 else APPEARANCE_LIGHT_STATUS_BARS or APPEARANCE_LIGHT_NAVIGATION_BARS
    window.insetsController?.setSystemBarsAppearance(light, APPEARANCE_LIGHT_STATUS_BARS or APPEARANCE_LIGHT_NAVIGATION_BARS)
    val content = findViewById<ViewGroup>(android.R.id.content)
    content.getChildAt(0).setOnApplyWindowInsetsListener { root, insets ->
        val taken = insets.getInsets(Type.systemBars() or Type.displayCutout() or Type.ime())
        root.setPadding(taken.left, taken.top, taken.right, taken.bottom)
        insets
    }
}
