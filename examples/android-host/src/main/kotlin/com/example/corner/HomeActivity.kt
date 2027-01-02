package com.example.corner

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.res.Configuration
import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.PopupMenu
import android.widget.TextView
import android.widget.Toast
import kotlin.math.min
import kotlin.math.roundToInt

/** The first screen of the app, with the shopping list as one of its parts. */
class HomeActivity : Activity() {
    private lateinit var list: MiniAppView

    /** Whom this screen shows. */
    private var account: Account? = null
    private var points: Int? = null

    /** Android needs a moment to open the other screen. Until then a second tap would open another one. */
    private var opening = false

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        list = MiniAppView(this)
        showAccount()
    }

    override fun onStart() {
        super.onStart()
        list.seen = true
        askForPoints()
    }

    /** Somebody can have signed in or out meanwhile, or the login has ended. */
    override fun onResume() {
        super.onResume()
        opening = false
        if (account !== corner.shop.account) showAccount()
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

    private fun showAccount() {
        account = corner.shop.account
        points = null
        draw()
        list.show(account)
    }

    /** The app's own part. It is there whatever becomes of the mini app. */
    private fun draw() {
        val name = account?.name
        (list.parent as? ViewGroup)?.removeView(list)
        if (name == null) {
            drawScreen(R.layout.signed_out)
            findViewById<View>(R.id.sign_in_mina).setOnClickListener { signIn("mina") }
            findViewById<View>(R.id.sign_in_ben).setOnClickListener { signIn("ben") }
            return
        }
        drawScreen(R.layout.home)
        findViewById<Button>(R.id.account).apply {
            text = name
            setOnClickListener(::showMenu)
        }
        findViewById<View>(R.id.open).setOnClickListener { openList() }
        findViewById<ViewGroup>(R.id.list).addView(list, ViewGroup.LayoutParams.MATCH_PARENT, cardHeight())
        showPoints()
    }

    /**
     * The card has room for three things, so it grows with the letters. But some of this screen is always next to it: a page
     * can keep every touch for itself, and the user must be able to scroll past it.
     */
    private fun cardHeight(): Int {
        val window = resources.configuration.screenHeightDp * resources.displayMetrics.density
        return min(resources.getDimension(R.dimen.card_height) * resources.configuration.fontScale, 0.6f * window).roundToInt()
    }

    private fun openList() {
        if (opening) return
        opening = true
        startActivity(Intent(this, ListActivity::class.java))
    }

    private fun askForPoints() = corner.shop.points {
        points = it
        showPoints()
    }

    private fun showPoints() {
        val known = points ?: return
        findViewById<TextView>(R.id.points)?.text = resources.getQuantityString(R.plurals.points, known, known)
    }

    private fun signIn(user: String) = corner.shop.signIn(user) { worked ->
        if (isDestroyed) return@signIn
        if (!worked) return@signIn say(R.string.no_sign_in)
        showAccount()
        askForPoints()
    }

    private fun showMenu(button: View) = PopupMenu(this, button).run {
        inflate(R.menu.account)
        setOnMenuItemClickListener { item ->
            if (item.itemId == R.id.sign_out) corner.signOut() else askToDelete()
            true
        }
        show()
    }

    private fun askToDelete() {
        AlertDialog.Builder(this)
            .setMessage(R.string.delete_question)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(R.string.delete) { _, _ -> delete() }
            .show()
    }

    /** The user hears that it is done only when it is. Somebody else can have signed in by then, and stays. */
    private fun delete() {
        val account = account ?: return
        corner.miniApps.erase(account) { done ->
            if (done && account === corner.shop.account) corner.signOut()
            say(if (done) R.string.deleted else R.string.not_deleted)
        }
    }

    private fun say(text: Int) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()
}
