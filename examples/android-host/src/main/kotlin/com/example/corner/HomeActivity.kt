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
import kotlin.math.roundToInt

/** The first screen of the app, with the shopping list as one of its parts. */
class HomeActivity : Activity() {
    private lateinit var list: MiniAppView
    private var points: Int? = null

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
        points = null
        draw()
        list.show(corner.shop.account)
    }

    /** The app's own part. It is there whatever becomes of the mini app. */
    private fun draw() {
        val account = corner.shop.account
        (list.parent as? ViewGroup)?.removeView(list)
        if (account == null) {
            drawScreen(R.layout.signed_out)
            findViewById<View>(R.id.sign_in_mina).setOnClickListener { signIn("mina") }
            findViewById<View>(R.id.sign_in_ben).setOnClickListener { signIn("ben") }
            return
        }
        drawScreen(R.layout.home)
        findViewById<Button>(R.id.account).apply {
            text = account.name
            setOnClickListener(::showMenu)
        }
        findViewById<View>(R.id.open).setOnClickListener { startActivity(Intent(this, ListActivity::class.java)) }
        // The card has room for three things, so it grows with the letters.
        val height = resources.getDimension(R.dimen.card_height) * resources.configuration.fontScale
        findViewById<ViewGroup>(R.id.list).addView(list, ViewGroup.LayoutParams.MATCH_PARENT, height.roundToInt())
        showPoints()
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
        if (!worked) return@signIn say(R.string.no_sign_in)
        showAccount()
        askForPoints()
    }

    private fun showMenu(button: View) = PopupMenu(this, button).run {
        inflate(R.menu.account)
        setOnMenuItemClickListener { item ->
            if (item.itemId == R.id.sign_out) signOut() else askToDelete()
            true
        }
        show()
    }

    private fun signOut() {
        corner.signOut()
        showAccount()
    }

    private fun askToDelete() {
        AlertDialog.Builder(this)
            .setMessage(R.string.delete_question)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(R.string.delete) { _, _ -> delete() }
            .show()
    }

    /** The user hears that it is done only when it is. */
    private fun delete() {
        val account = corner.shop.account ?: return
        corner.miniApps.erase(account) { done ->
            if (done) signOut()
            say(if (done) R.string.deleted else R.string.not_deleted)
        }
    }

    private fun say(text: Int) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()
}
