package com.expensetracker.companion.ui

import android.app.NotificationManager
import android.content.Intent
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.expensetracker.companion.data.Categories
import com.expensetracker.companion.data.PreferencesManager
import com.expensetracker.companion.data.ReviewApi
import com.expensetracker.companion.data.SplitApi
import com.expensetracker.companion.data.model.UnreviewedTransaction
import com.expensetracker.companion.databinding.ActivityReviewBinding
import com.expensetracker.companion.databinding.ItemReviewBinding
import com.expensetracker.companion.reminder.Reminder
import com.expensetracker.companion.reminder.ReviewRules
import com.google.android.material.chip.Chip
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.snackbar.Snackbar
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Files unsorted expenses: today's first, older ones one tap away. */
class ReviewActivity : AppCompatActivity() {

    private lateinit var binding: ActivityReviewBinding
    private lateinit var api: ReviewApi
    private var today = listOf<UnreviewedTransaction>()
    private var older = listOf<UnreviewedTransaction>()
    private var showingToday = true
    private val adapter = Adapter()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityReviewBinding.inflate(layoutInflater)
        setContentView(binding.root)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        ViewCompat.setOnApplyWindowInsetsListener(binding.root) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }
        binding.toolbar.setNavigationOnClickListener { finish() }
        binding.list.layoutManager = LinearLayoutManager(this)
        binding.list.adapter = adapter
        lifecycleScope.launch { Categories.refresh(PreferencesManager(this@ReviewActivity)) }
        binding.btnRetry.setOnClickListener { load() }
        binding.btnScreenshot.setOnClickListener {
            startActivity(Intent(this, SplitActivity::class.java).putExtra(SplitActivity.EXTRA_PICK, true))
        }
        binding.toggle.check(binding.btnToday.id)
        binding.toggle.addOnButtonCheckedListener { _, id, checked ->
            if (checked) {
                showingToday = id == binding.btnToday.id
                render()
            }
        }
        getSystemService(NotificationManager::class.java).cancel(Reminder.NOTIFICATION_ID)
    }

    override fun onResume() {
        super.onResume()
        load()
        loadSplits()
    }

    private fun loadSplits() {
        lifecycleScope.launch {
            val bills = runCatching { SplitApi(PreferencesManager(this@ReviewActivity)).pending() }
                .getOrDefault(emptyList())
            binding.btnSplits.visibility = if (bills.isEmpty()) View.GONE else View.VISIBLE
            binding.btnSplits.text = "To split (${bills.size})"
            binding.btnSplits.setOnClickListener {
                val labels = bills.map { "${ReviewRules.rupees(it.amountInr)} · ${it.merchant}" }.toTypedArray()
                MaterialAlertDialogBuilder(this@ReviewActivity)
                    .setTitle("Which bill?")
                    .setItems(labels) { _, which ->
                        startActivity(Intent(this@ReviewActivity, SplitActivity::class.java)
                            .putExtra(SplitActivity.EXTRA_TXN_ID, bills[which].txnId))
                    }
                    .show()
            }
        }
    }

    private fun load() {
        api = ReviewApi(PreferencesManager(this))
        binding.progress.visibility = View.VISIBLE
        binding.empty.visibility = View.GONE
        lifecycleScope.launch {
            try {
                val since = intent.getLongExtra(EXTRA_SINCE_MS, 0L).takeIf { it > 0 }
                    ?: ReviewRules.windowStartMs(LocalDate.now(), ZoneId.systemDefault())
                val split = ReviewRules.split(api.unreviewed(), since)
                today = split.first
                older = split.second
                render()
            } catch (e: Exception) {
                today = emptyList()
                older = emptyList()
                adapter.items = emptyList()
                binding.tvSummary.text = ""
                showEmpty("Can't reach the Passbook server.\nCheck the address under Settings.", retry = true)
            } finally {
                binding.progress.visibility = View.GONE
            }
        }
    }

    private fun render() {
        val items = if (showingToday) today else older
        adapter.items = items
        binding.btnToday.text = "Today (${today.size})"
        binding.btnEarlier.text = "Earlier (${older.size})"
        val total = ReviewRules.rupees(items.sumOf { it.amountInr })
        val noun = if (items.size == 1) "expense" else "expenses"
        binding.tvSummary.text = if (items.isEmpty()) "" else "${items.size} $noun · $total"
        if (items.isEmpty()) {
            showEmpty(if (showingToday) "Nothing to sort today." else "No older expenses to sort.", retry = false)
        } else {
            binding.empty.visibility = View.GONE
        }
    }

    private fun showEmpty(message: String, retry: Boolean) {
        binding.tvEmpty.text = message
        binding.btnRetry.visibility = if (retry) View.VISIBLE else View.GONE
        binding.empty.visibility = View.VISIBLE
    }

    /** Keeps the entry on screen until the server has accepted the change. */
    private fun send(done: String, id: Int, change: suspend () -> Unit) {
        lifecycleScope.launch {
            try {
                change()
                today = today.filterNot { it.id == id }
                older = older.filterNot { it.id == id }
                render()
                Snackbar.make(binding.root, done, Snackbar.LENGTH_SHORT).show()
            } catch (e: Exception) {
                render()
                Snackbar.make(binding.root, "Not saved: server unreachable", Snackbar.LENGTH_LONG).show()
            }
        }
    }

    /** The other spending categories, then the kinds of payment that are not spending. */
    private fun showMore(txn: UnreviewedTransaction, choose: (String) -> Unit) {
        val categories = Categories.current
        val common = COMMON.map { it.first }
        val options = categories.spending.filterNot { it in common }.map { it to it } +
            categories.paidTypes.map { it.value to "${it.label} (not spending)" }
        MaterialAlertDialogBuilder(this)
            .setTitle("Category or type")
            .setItems(options.map { it.second }.toTypedArray()) { _, which ->
                val value = options[which].first
                if (value == Categories.REPAYMENT) askWho(txn, choose) else choose(value)
            }
            .show()
    }

    /** Naming the person keeps their balance right. */
    private fun askWho(txn: UnreviewedTransaction, choose: (String) -> Unit) {
        lifecycleScope.launch {
            val splits = SplitApi(PreferencesManager(this@ReviewActivity))
            val people = runCatching { splits.people() }.getOrDefault(emptyList())
            val names = listOf("Don't change any balance") + people.map { it.second }
            MaterialAlertDialogBuilder(this@ReviewActivity)
                .setTitle("Repayment to whom?")
                .setItems(names.toTypedArray()) { _, which ->
                    if (which == 0) choose(Categories.REPAYMENT)
                    else send("Repayment recorded", txn.id) { splits.repaid(people[which - 1].first, txn.id) }
                }
                .show()
        }
    }

    private fun confirmNotExpense(txn: UnreviewedTransaction) {
        MaterialAlertDialogBuilder(this)
            .setTitle("Not an expense?")
            .setMessage("${ReviewRules.rupees(txn.amountInr)} · ${txn.displayMerchant} will be left out of your totals. This can't be undone here.")
            .setNegativeButton("Cancel", null)
            .setPositiveButton("Remove") { _, _ -> send("Removed", txn.id) { api.notAnExpense(txn.id) } }
            .show()
    }

    private inner class Adapter : RecyclerView.Adapter<Holder>() {
        var items = listOf<UnreviewedTransaction>()
            set(value) {
                field = value
                notifyDataSetChanged()
            }

        override fun getItemCount() = items.size

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int) =
            Holder(ItemReviewBinding.inflate(LayoutInflater.from(parent.context), parent, false))

        override fun onBindViewHolder(holder: Holder, position: Int) = holder.bind(items[position])
    }

    private inner class Holder(val item: ItemReviewBinding) : RecyclerView.ViewHolder(item.root) {
        fun bind(txn: UnreviewedTransaction) {
            item.tvMerchant.text = txn.displayMerchant
            item.tvAmount.text = ReviewRules.rupees(txn.amountInr)
            val time = ReviewRules.epochMs(txn.transactedAtUtc).takeIf { it > 0 }?.let {
                TIME.format(Instant.ofEpochMilli(it).atZone(ZoneId.systemDefault()))
            }
            item.tvMeta.text = listOfNotNull(time, txn.issuer).joinToString(" · ")

            // A view reused from another entry must not carry its tick over
            item.cbRemember.isChecked = false
            val named = !txn.merchantClean.isNullOrBlank() && !txn.merchantClean.equals("transaction", true)
            item.cbRemember.visibility = if (named) View.VISIBLE else View.GONE
            item.cbRemember.text = "Always use this for ${txn.merchantClean}"

            val choose = { category: String ->
                val remember = named && item.cbRemember.isChecked
                send("Filed under $category", txn.id) { api.assign(txn.id, category, remember) }
            }

            val suggestion = txn.suggestedCategory
            item.btnSuggest.visibility = if (suggestion == null) View.GONE else View.VISIBLE
            item.btnSuggest.text = "$suggestion, like last time"
            item.btnSuggest.setOnClickListener { suggestion?.let(choose) }

            item.chips.removeAllViews()
            (COMMON + MORE_LABEL to "").let {
                (COMMON.map { c -> c.second to c.first } + (MORE_LABEL to "")).forEach { (label, category) ->
                    item.chips.addView(Chip(item.root.context).apply {
                        text = label
                        setEnsureMinTouchTargetSize(true)
                        setOnClickListener {
                            if (category.isEmpty()) {
                                showMore(txn, choose)
                            } else {
                                choose(category)
                            }
                        }
                    })
                }
            }
            item.btnNotExpense.setOnClickListener { confirmNotExpense(txn) }
        }
    }

    companion object {
        const val EXTRA_SINCE_MS = "since_ms"
        private const val MORE_LABEL = "More…"
        private val COMMON = listOf(
            "Food & Dining" to "Food", "Grocery" to "Grocery", "Shopping & E-Commerce" to "Shopping",
            "Travel & Commute" to "Travel", "Fuel" to "Fuel")
        private val TIME = DateTimeFormatter.ofPattern("d MMM, h:mm a", Locale.ENGLISH)
    }
}
