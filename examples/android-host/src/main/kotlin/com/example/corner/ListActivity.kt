package com.example.corner

import android.app.Activity
import android.content.res.Configuration
import android.os.Bundle
import android.view.View
import android.view.ViewGroup

/** The same mini app on a screen of its own. */
class ListActivity : Activity() {
    private lateinit var list: MiniAppView
    private var account: Account? = null

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        account = corner.shop.account
        list = MiniAppView(this, onDone = ::finish)
        draw()
        list.show(account)
    }

    override fun onStart() {
        super.onStart()
        list.seen = true
    }

    /** The login can have ended while nobody saw this screen. */
    override fun onResume() {
        super.onResume()
        if (account == null || account !== corner.shop.account) finish()
    }

    override fun onStop() {
        list.seen = false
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
