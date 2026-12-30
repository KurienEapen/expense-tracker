package com.expensetracker.companion.ui

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.Toast

/** The only door other apps have: it passes on a shared picture and nothing else. */
class ShareActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        @Suppress("DEPRECATION")
        val picture = intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM)
        // content:// only, so no app can point us at one of our own files
        if (intent.action == Intent.ACTION_SEND && picture?.scheme == "content") {
            try {
                startActivity(
                    Intent(this, SplitActivity::class.java)
                        .setData(picture)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
            } catch (e: SecurityException) {
                // The sending app did not let us read the picture
                Toast.makeText(this, "Couldn't open that picture. Use Add screenshot instead.", Toast.LENGTH_LONG).show()
            }
        }
        finish()
    }
}
