package com.example.corner

import android.app.Activity
import android.content.res.Configuration
import android.os.Bundle
import android.view.View
import android.view.ViewGroup

/** The same mini app on a screen of its own. */
class ListActivity : Activity() {
    private lateinit var list: MiniAppView

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        list = MiniAppView(this, onDone = ::finish)
        draw()
        list.show(corner.shop.account)
    }

    override fun onStart() {
        super.onStart()
        list.seen = true
    }

    override fun onStop() {
        list.seen = false
        // Nobody comes back to this screen, and `onDestroy` can take its time.
        if (isFinishing) list.show(null)
        super.onStop()
    }

    override fun onDestroy() {
        list.show(null)
        super.onDestroy()
    }

    override fun onConfigurationChanged(configuration: Configuration) {
        super.onConfigurationChanged(configuration)
        draw()
        list.follow(configuration)
    }

    private fun draw() {
        (list.parent as? ViewGroup)?.removeView(list)
        drawScreen(R.layout.list)
        findViewById<View>(R.id.close).setOnClickListener { finish() }
        findViewById<ViewGroup>(R.id.list).addView(list)
    }
}
