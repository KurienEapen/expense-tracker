package com.expensetracker.companion.data

import com.google.gson.Gson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request

/** The same type and category choices as the website; the server's list wins when it answers. */
data class Categories(val paid: List<Option>, val spending: List<String>) {
    data class Option(val value: String, val label: String)

    /** Kinds of payment that need no category. */
    val paidTypes get() = paid.filter { it.value.isNotEmpty() }

    companion object {
        const val REPAYMENT = "Repayments"

        private val BUILT_IN = Categories(
            listOf(
                Option("", "Spending"), Option(REPAYMENT, "Repayment"), Option("Self Transfer", "Own transfer"),
                Option("Pass-through", "Pass-through"), Option("Card Bill Payment", "Card bill payment"),
                Option("Investment", "Investment"),
                Option("Cash Withdrawal", "Cash withdrawal")),
            listOf(
                "Food & Dining", "Grocery", "Shopping & E-Commerce", "Travel & Commute", "Fuel",
                "Bills & Utilities", "Entertainment & Subscriptions", "Health & Medical", "Loans",
                "Gifts", "Donation", "Other"))

        @Volatile
        var current = BUILT_IN
            private set

        suspend fun refresh(prefs: PreferencesManager): Categories = withContext(Dispatchers.IO) {
            runCatching {
                val url = prefs.serverUrl.trim().trimEnd('/') + "/api/v1/categories/types"
                OkHttpClient().newCall(Request.Builder().url(url).build()).execute().use { response ->
                    check(response.isSuccessful)
                    current = Gson().fromJson(response.body?.string(), Categories::class.java)
                }
            }
            current
        }
    }
}
