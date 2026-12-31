package com.expensetracker.companion.ui

import android.view.LayoutInflater
import android.widget.LinearLayout
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.expensetracker.companion.R
import com.expensetracker.companion.data.Categories
import com.expensetracker.companion.data.PreferencesManager
import com.expensetracker.companion.data.RefusedException
import com.expensetracker.companion.data.ReviewApi
import com.expensetracker.companion.databinding.DialogCategoryBinding
import com.google.android.material.button.MaterialButton
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import kotlinx.coroutines.launch

/** The categories one tap away, with the short name on their chip. */
internal val COMMON_CATEGORIES = listOf(
    "Food & Dining" to "Food", "Grocery" to "Grocery", "Shopping & E-Commerce" to "Shopping",
    "Travel & Commute" to "Travel", "Fuel" to "Fuel")
internal const val MORE_LABEL = "More…"
internal const val NEW_CATEGORY = "+new"
internal const val NEW_CATEGORY_LABEL = "New category…"

/** Even boxes, three across; a last row with fewer stretches to fill the width. */
internal fun LinearLayout.showChoices(labels: List<String>, picked: Int? = null, tapped: (Int) -> Unit) {
    removeAllViews()
    val gap = (8 * resources.displayMetrics.density).toInt()
    val inflater = LayoutInflater.from(context)
    labels.withIndex().chunked(3).forEach { row ->
        val line = LinearLayout(context).apply { isBaselineAligned = false }
        row.forEachIndexed { column, (index, label) ->
            val button = inflater.inflate(R.layout.button_choice, line, false) as MaterialButton
            button.text = if (index == picked) "✓ $label" else label
            if (picked != null) {
                button.isCheckable = true
                button.isChecked = index == picked
            }
            button.setOnClickListener { tapped(index) }
            (button.layoutParams as LinearLayout.LayoutParams).marginStart = if (column == 0) 0 else gap
            line.addView(button)
        }
        addView(line, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = gap })
    }
}

internal fun reason(e: Exception) = (e as? RefusedException)?.message ?: "server unreachable"

/** Added on the server first, so the website has it too; then it is used here. */
internal fun AppCompatActivity.askNewCategory(choose: (String) -> Unit) {
    val prefs = PreferencesManager(this)
    val form = DialogCategoryBinding.inflate(layoutInflater)
    val dialog = MaterialAlertDialogBuilder(this)
        .setTitle("New category")
        .setView(form.root)
        .setNegativeButton("Cancel", null)
        .setPositiveButton("Add and use", null)
        .show()
    val add = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
    add.setOnClickListener {
        add.isEnabled = false
        lifecycleScope.launch {
            try {
                val name = ReviewApi(prefs).addCategory(form.etCategory.text.toString().trim())
                Categories.refresh(prefs)
                dialog.dismiss()
                choose(name)
            } catch (e: Exception) {
                add.isEnabled = true
                form.categoryBox.error = "Not added: ${reason(e)}"
            }
        }
    }
}
