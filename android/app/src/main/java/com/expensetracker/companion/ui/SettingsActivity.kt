package com.expensetracker.companion.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import androidx.activity.addCallback
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import com.expensetracker.companion.data.PreferencesManager
import com.expensetracker.companion.data.SmsBackfillHelper
import com.expensetracker.companion.databinding.ActivitySettingsBinding
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.snackbar.Snackbar
import kotlinx.coroutines.launch

/** Connection and message options, on their own screen with Back to return. */
class SettingsActivity : AppCompatActivity() {

    private lateinit var binding: ActivitySettingsBinding
    private lateinit var prefs: PreferencesManager

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivitySettingsBinding.inflate(layoutInflater)
        setContentView(binding.root)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        ViewCompat.setOnApplyWindowInsetsListener(binding.root) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }
        prefs = PreferencesManager(this)

        // A rotated screen keeps what was typed
        if (savedInstanceState == null) {
            binding.etServerUrl.setText(prefs.serverUrl)
            binding.etDeviceId.setText(prefs.deviceId)
            binding.etDeviceSecret.setText(prefs.deviceSecret)
            binding.etStartDate.setText(prefs.collectionStartDate)
        }
        binding.etStartDate.setOnClickListener { showDatePicker() }

        onBackPressedDispatcher.addCallback(this) { leave() }
        binding.toolbar.setNavigationOnClickListener { leave() }
        binding.btnSaveSettings.setOnClickListener { save() }
        binding.btnOpenIgnoredRules.setOnClickListener {
            IgnoredRulesBottomSheetFragment.newInstance()
                .show(supportFragmentManager, IgnoredRulesBottomSheetFragment.TAG)
        }
        setUpBackfill()
    }

    private fun changed() =
        binding.etServerUrl.text.toString() != prefs.serverUrl ||
            binding.etDeviceId.text.toString() != prefs.deviceId ||
            binding.etDeviceSecret.text.toString() != prefs.deviceSecret ||
            binding.etStartDate.text.toString() != prefs.collectionStartDate

    /** Back must not silently throw away what was typed. */
    private fun leave() {
        if (!changed()) {
            finish()
            return
        }
        MaterialAlertDialogBuilder(this)
            .setTitle("Discard changes?")
            .setNegativeButton("Keep editing", null)
            .setPositiveButton("Discard") { _, _ -> finish() }
            .show()
    }

    private fun save() {
        val startDate = binding.etStartDate.text.toString().trim()
        if (!startDate.matches(Regex("""^\d{4}-\d{2}-\d{2}$"""))) {
            binding.etStartDate.error = "Use YYYY-MM-DD"
            return
        }
        prefs.serverUrl = binding.etServerUrl.text.toString()
        prefs.deviceId = binding.etDeviceId.text.toString()
        prefs.deviceSecret = binding.etDeviceSecret.text.toString()
        prefs.collectionStartDate = startDate
        showSnackbar("Saved")
    }

    private fun setUpBackfill() {
        // Backfill tile
        binding.btnBackfillAction.setOnClickListener {
            val smsGranted = ContextCompat.checkSelfPermission(
                this, Manifest.permission.READ_SMS
            ) == PackageManager.PERMISSION_GRANTED

            if (!smsGranted) {
                showSnackbar("Grant SMS read permission first — use Bank texts on the home screen.", isError = true)
                return@setOnClickListener
            }
            binding.btnBackfillAction.isEnabled = false
            binding.btnBackfillAction.text = "Scanning..."
            lifecycleScope.launch {
                val count = SmsBackfillHelper(this@SettingsActivity).backfillRecentBankSms(90)
                binding.btnBackfillAction.isEnabled = true
                binding.btnBackfillAction.text = "Read"
                if (count > 0) {
                    showSnackbar("$count bank messages from ${prefs.collectionStartDate} queued for server sync.")
                } else {
                    showSnackbar("No new bank messages found since ${prefs.collectionStartDate}.")
                }
            }
        }
    }

    private fun showDatePicker() {
        val currentStr = binding.etStartDate.text.toString().trim()
        val cal = java.util.Calendar.getInstance()
        try {
            val parts = currentStr.split("-")
            if (parts.size == 3) {
                cal.set(parts[0].toInt(), parts[1].toInt() - 1, parts[2].toInt())
            }
        } catch (_: Exception) {}

        val picker = android.app.DatePickerDialog(
            this,
            { _, year, month, day ->
                val formatted = String.format("%04d-%02d-%02d", year, month + 1, day)
                binding.etStartDate.setText(formatted)
            },
            cal.get(java.util.Calendar.YEAR),
            cal.get(java.util.Calendar.MONTH),
            cal.get(java.util.Calendar.DAY_OF_MONTH)
        )
        picker.show()
    }

    private fun showSnackbar(message: String, isError: Boolean = false) {
        val snackbar = Snackbar.make(binding.root, message, Snackbar.LENGTH_LONG)
        if (isError) snackbar.setActionTextColor(ContextCompat.getColor(this, com.expensetracker.companion.R.color.status_warning))
        snackbar.show()
    }
}
