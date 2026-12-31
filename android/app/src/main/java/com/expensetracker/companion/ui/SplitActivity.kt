package com.expensetracker.companion.ui

import android.app.NotificationManager
import android.net.Uri
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.widget.ArrayAdapter
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import com.expensetracker.companion.data.BillShare
import com.expensetracker.companion.data.Categories
import com.expensetracker.companion.data.Draft
import com.expensetracker.companion.data.DraftMatch
import com.expensetracker.companion.data.PreferencesManager
import com.expensetracker.companion.data.SplitApi
import com.expensetracker.companion.data.TextLine
import com.expensetracker.companion.databinding.ActivitySplitBinding
import com.expensetracker.companion.databinding.ItemSplitPersonBinding
import com.expensetracker.companion.reminder.ReviewRules
import com.expensetracker.companion.reminder.SplitMath
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.snackbar.Snackbar
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.math.abs

/**
 * Splits one payment, or records a bill a friend paid. A screenshot fills it in;
 * the user checks the amounts and names before anything is saved.
 */
class SplitActivity : AppCompatActivity() {

    private lateinit var binding: ActivitySplitBinding
    private lateinit var api: SplitApi
    private val rows = mutableListOf<Row>()

    /** The payment being split, or -1 while only a screenshot is known. */
    private var txnId = -1
    private var total = 0.0
    private var friendPaid = false
    private var payerId: Int? = null
    private var title_ = ""
    private var day: String? = null

    /** The spending category picked here; null leaves the payment's own as it is. */
    private var category: String? = null

    /** Payments of the screenshot's amount, offered first when choosing. */
    private var sameAmount = listOf<DraftMatch>()

    /** True once the rows come from a screenshot, which says who has paid. */
    private var paidKnown = false

    private class Row(
        val view: ItemSplitPersonBinding, var personId: Int? = null, var sameAs: Int? = null, var paid: Boolean = false)

    private val pickPicture = registerForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        uri?.let(::readScreenshot)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivitySplitBinding.inflate(layoutInflater)
        setContentView(binding.root)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        ViewCompat.setOnApplyWindowInsetsListener(binding.root) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }
        api = SplitApi(PreferencesManager(this))
        binding.spCategory.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, Categories.current.spending)
        binding.toolbar.setNavigationOnClickListener { finish() }
        binding.btnScreenshot.setOnClickListener { pickPicture.launch("image/*") }
        binding.btnAddPerson.setOnClickListener { addRow() }
        binding.btnPayment.setOnClickListener { choosePayment() }
        binding.btnEqual.setOnClickListener { divideEqually() }
        binding.btnSave.setOnClickListener { save() }
        binding.btnJustMe.setOnClickListener { work("Saved as your own expense") { api.justMe(txnId, category) } }

        useCategory(intent.getStringExtra(EXTRA_CATEGORY))
        txnId = intent.getIntExtra(EXTRA_TXN_ID, -1)
        if (txnId > 0) {
            getSystemService(NotificationManager::class.java).cancel(txnId)
            loadBill()
        } else {
            binding.tvBill.text = "Add a split"
            binding.tvNote.text = "Choose a screenshot from Google Pay, Splitwise or your bill-splitting app."
            intent.data?.let(::readScreenshot)
            if (savedInstanceState == null && intent.getBooleanExtra(EXTRA_PICK, false)) pickPicture.launch("image/*")
        }
        updateButtons()
    }

    private fun updateButtons() {
        binding.btnJustMe.visibility = if (txnId > 0 && !friendPaid) View.VISIBLE else View.GONE
        binding.btnSave.isEnabled = txnId > 0 || friendPaid
        binding.btnSave.text = if (friendPaid) "Save" else "Save split"
        binding.friendBox.visibility = if (friendPaid) View.VISIBLE else View.GONE
        binding.peopleBox.visibility = if (friendPaid) View.GONE else View.VISIBLE
        binding.categoryBox.visibility = if (txnId > 0 && !friendPaid) View.VISIBLE else View.GONE
    }

    /** Preselects what is already known; an unsorted payment leaves the choice open. */
    private fun useCategory(name: String?) {
        if (name != null && name in Categories.current.spending) category = name
        showCategories()
    }

    private fun showCategories() {
        val other = category?.takeIf { it !in COMMON_CATEGORIES.map { c -> c.first } }
        val shown = COMMON_CATEGORIES + ("" to MORE_LABEL) + listOfNotNull(other?.let { it to it })
        binding.choices.showChoices(shown.map { it.second }, shown.indexOfFirst { it.first == category }) { index ->
            val name = shown[index].first
            if (name.isEmpty()) {
                showCategories() // a tap ticks the box, and this one is no choice
                moreCategories()
            } else {
                category = if (name == category) null else name
                showCategories()
            }
        }
    }

    private fun moreCategories() {
        val common = COMMON_CATEGORIES.map { it.first }
        val names = Categories.current.spending.filterNot { it in common } + NEW_CATEGORY_LABEL
        MaterialAlertDialogBuilder(this)
            .setTitle("Category")
            .setItems(names.toTypedArray()) { _, which ->
                if (names[which] == NEW_CATEGORY_LABEL) askNewCategory(::pick) else pick(names[which])
            }
            .show()
    }

    private fun pick(name: String) {
        category = name
        showCategories()
    }

    private fun loadBill() {
        lifecycleScope.launch {
            try {
                val bill = api.bill(txnId)
                total = bill.amountInr
                binding.tvBill.text = "${ReviewRules.rupees(bill.amountInr)} · ${bill.merchant}"
                if (binding.tvNote.text.isEmpty()) {
                    binding.tvNote.text = listOfNotNull(day(bill.date), bill.account).joinToString(" · ")
                }
                if (category == null) useCategory(bill.category)
                bill.myShareInr?.let { binding.etMine.setText(plain(it)) }
                if (rows.isEmpty()) bill.people.forEach { addRow(it.name, it.amountInr) }
            } catch (e: Exception) {
                binding.tvNote.text = "Can't reach the Passbook server."
            }
        }
    }

    private fun readScreenshot(uri: Uri) {
        binding.progress.visibility = View.VISIBLE
        lifecycleScope.launch {
            try {
                show(api.read(recognise(uri), intent.getIntExtra(EXTRA_TXN_ID, -1).takeIf { it > 0 }))
            } catch (e: Exception) {
                binding.tvNote.text = e.message ?: "Couldn't read this screenshot."
            } finally {
                binding.progress.visibility = View.GONE
            }
        }
    }

    /** Text recognition runs on the phone; only the words and where they sit are sent on. */
    private suspend fun recognise(uri: Uri): List<TextLine> = suspendCancellableCoroutine { done ->
        val reader = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
        reader.process(InputImage.fromFilePath(this, uri))
            .addOnSuccessListener { text ->
                done.resume(text.textBlocks.flatMap { it.lines }.mapNotNull { line ->
                    line.boundingBox?.let { TextLine(line.text, it.left, it.top, it.right, it.bottom) }
                })
            }
            .addOnFailureListener { done.resumeWithException(it) }
            .addOnCompleteListener { reader.close() }
    }

    private fun show(draft: Draft) {
        val notes = draft.warnings.toMutableList()
        val opened = intent.getIntExtra(EXTRA_TXN_ID, -1)
        friendPaid = opened <= 0 && draft.payerIsMe == false
        title_ = draft.title ?: ""
        day = draft.day

        sameAmount = draft.matches.orEmpty()
        paidKnown = draft.people.any { it.paid != null }
        if (opened > 0) {
            if (total > 0 && abs(total - draft.totalInr) > 1) {
                notes.add("The screenshot says ${ReviewRules.rupees(draft.totalInr)}, not this payment's amount.")
            }
            if (draft.payerIsMe == false) notes.add("The screenshot says ${draft.payer?.name ?: "someone else"} paid.")
        } else {
            total = draft.totalInr
            txnId = draft.match?.txnId ?: -1
            useCategory(draft.match?.category)
            binding.tvBill.text = "${ReviewRules.rupees(draft.totalInr)} · ${draft.match?.merchant ?: title_.ifBlank { draft.app }}"
            when {
                friendPaid -> notes.add(0, "${draft.payer?.name ?: "A friend"} paid. Your share counts as your spending.")
                draft.match != null -> notes.add(0, matched(draft.match))
                sameAmount.size > 1 -> notes.add(0, "${sameAmount.size} payments are this amount. Choose the right one.")
                else -> notes.add(0, "No payment of this amount found. Choose it yourself, or wait for its bank message.")
            }
            // The split table does not say who paid
            if (draft.payerIsMe == null && draft.match == null && sameAmount.isEmpty()) {
                friendPaid = true
                notes.add("Fill in who paid if it wasn't you.")
            }
            binding.btnPayment.visibility = if (draft.payerIsMe == false) View.GONE else View.VISIBLE
            binding.btnPayment.text = if (draft.match == null) "Choose payment" else "Change payment"
        }

        draft.myShareInr?.let { binding.etMine.setText(plain(it)) }
        draft.payer?.let { payer ->
            binding.etPayer.setText(payer.name)
            payerId = payer.personId.takeIf { payer.confirmed }
            binding.cbPayer.visibility = if (payer.personId != null && !payer.confirmed) View.VISIBLE else View.GONE
            binding.cbPayer.text = "Same person as ${payer.matchName}?"
            binding.cbPayer.isChecked = false
            binding.cbPayer.setOnCheckedChangeListener { _, checked -> payerId = payer.personId.takeIf { checked } }
        }

        binding.people.removeAllViews()
        rows.clear()
        draft.people.filterNot { it.isMe }.forEach { person ->
            val row = addRow(person.name, person.amountInr)
            row.paid = person.paid == true
            val hint = listOfNotNull(
                person.matchName?.takeIf { person.confirmed && !it.equals(person.name, true) }?.let { "Known as $it" },
                "Marked paid. Saving settles their share.".takeIf { person.paid == true })
            row.view.tvHint.text = hint.joinToString(" · ")
            row.view.tvHint.visibility = if (hint.isEmpty()) View.GONE else View.VISIBLE
            if (person.personId != null && person.confirmed) row.personId = person.personId
            if (person.personId != null && !person.confirmed) {
                row.sameAs = person.personId
                row.view.cbSame.text = "Same person as ${person.matchName}?"
                row.view.cbSame.visibility = View.VISIBLE
            }
        }
        binding.tvNote.text = notes.joinToString("\n")
        updateButtons()
    }

    private fun matched(payment: DraftMatch): String {
        val split = if (payment.alreadySplit) " It is already split; saving replaces that." else ""
        return "Matched your payment of ${day(payment.date)} (${payment.account}).$split"
    }

    private fun day(iso: String): String =
        LocalDate.parse(iso).format(DateTimeFormatter.ofPattern("d MMM yyyy", Locale.ENGLISH))

    /** Same-amount payments first, then everything recent, for a bill that differs by a tip or discount. */
    private fun choosePayment() {
        lifecycleScope.launch {
            val recent = runCatching { api.payments() }.getOrElse {
                Snackbar.make(binding.root, "Can't reach the Passbook server", Snackbar.LENGTH_LONG).show()
                return@launch
            }
            val first = sameAmount.map { it.txnId }.toSet()
            val options = sameAmount + recent.filterNot { it.txnId in first }
            val labels = options.map {
                "${ReviewRules.rupees(it.amountInr)} · ${it.merchant}\n${day(it.date)} · ${it.account}" +
                    if (it.alreadySplit) " · already split" else ""
            }
            MaterialAlertDialogBuilder(this@SplitActivity)
                .setTitle("Which payment?")
                .setItems(labels.toTypedArray()) { _, which -> use(options[which]) }
                .show()
        }
    }

    private fun use(payment: DraftMatch) {
        txnId = payment.txnId
        friendPaid = false
        category = null // the last payment's
        useCategory(payment.category)
        binding.tvBill.text = "${ReviewRules.rupees(payment.amountInr)} · ${payment.merchant}"
        binding.tvNote.text = buildString {
            append("Linked to your payment of ${day(payment.date)} (${payment.account}).")
            if (abs(total - payment.amountInr) > 1) {
                append(" The screenshot says ${ReviewRules.rupees(total)}, so check the shares.")
            }
        }
        binding.btnPayment.text = "Change payment"
        updateButtons()
    }

    private fun addRow(name: String = "", amount: Double? = null): Row {
        val view = ItemSplitPersonBinding.inflate(LayoutInflater.from(this), binding.people, true)
        val row = Row(view)
        view.etName.setText(name)
        amount?.let { view.etAmount.setText(plain(it)) }
        view.btnRemove.setOnClickListener {
            binding.people.removeView(view.root)
            rows.remove(row)
        }
        rows.add(row)
        return row
    }

    private fun divideEqually() {
        if (rows.isEmpty() || total <= 0) return
        val (mine, each) = SplitMath.equal(total, rows.size)
        binding.etMine.setText(plain(mine))
        rows.forEach { it.view.etAmount.setText(plain(each)) }
    }

    private fun save() {
        val mine = binding.etMine.text.toString().toDoubleOrNull()
        if (mine == null) {
            binding.etMine.error = "Enter your share"
            return
        }
        if (friendPaid) {
            val name = binding.etPayer.text.toString().trim()
            if (name.isEmpty()) {
                binding.etPayer.error = "Who paid?"
                return
            }
            val category = binding.spCategory.selectedItem.toString()
            work("Saved. You owe $name ${ReviewRules.rupees(mine)}") {
                api.friendPaid(payerId, name, mine, title_.ifBlank { "Paid by $name" }, category, day)
            }
            return
        }
        val paid = mutableSetOf<Int>()
        var position = 0
        val people = rows.mapNotNull { row ->
            val name = row.view.etName.text.toString().trim()
            val amount = row.view.etAmount.text.toString().toDoubleOrNull() ?: 0.0
            if (name.isEmpty() && amount == 0.0) return@mapNotNull null
            val id = row.sameAs.takeIf { row.view.cbSame.isChecked } ?: row.personId
            if (row.paid) paid.add(position)
            position++
            BillShare(id, name, amount)
        }
        work("Split saved") { api.save(txnId, mine, people, paid.takeIf { paidKnown }, binding.cbCarried.isChecked, category) }
    }

    private fun work(done: String, change: suspend () -> Unit) {
        binding.btnSave.isEnabled = false
        lifecycleScope.launch {
            try {
                change()
                Toast.makeText(this@SplitActivity, done, Toast.LENGTH_SHORT).show()
                finish()
            } catch (e: Exception) {
                binding.btnSave.isEnabled = true
                Snackbar.make(binding.root, "Not saved: ${e.message}", Snackbar.LENGTH_LONG).show()
            }
        }
    }

    private fun plain(amount: Double): String =
        if (amount == Math.floor(amount)) amount.toLong().toString() else "%.2f".format(java.util.Locale.US, amount)

    companion object {
        const val EXTRA_TXN_ID = "txn_id"
        const val EXTRA_CATEGORY = "category"
        const val EXTRA_PICK = "pick_screenshot"
    }
}
