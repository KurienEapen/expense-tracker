package com.expensetracker.companion.data

import com.google.gson.Gson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request

/** The same type and category choices as the website. The last list from the server is kept for when it can't be reached. */
data class Categories(val paid: List<Option>, val spending: List<String>) {
    data class Option(val value: String, val label: String)

    /** Kinds of payment that need no category. */
    val paidTypes get() = paid.filter { it.value.isNotEmpty() }

    companion object {
        const val REPAYMENT = "Repayments"

        private val BUILT_IN = Categories(
            listOf(
                Option("", "Spending"), Option(REPAYMENT, "Repayment"), Option("Self Transfer", "Own transfer"),
                Option("Set aside", "Set aside"),
                Option("Pass-through", "Pass-through"), Option("Card Bill Payment", "Card bill payment"),
                Option("Investment", "Investment"),
                Option("Cash Withdrawal", "Cash withdrawal")),
            listOf(
                "Food & Dining", "Grocery", "Shopping & E-Commerce", "Travel & Commute", "Fuel",
                "Bills & Utilities", "Entertainment & Subscriptions", "Health & Medical", "Personal Care", "Loans",
                "Gifts", "Software & Tools", "Family Support", "Donation", "Other"))

        @Volatile
        var current = BUILT_IN
            private set

        /** A list only counts when it is whole: half an answer would leave the picker empty. */
        fun parse(json: String?): Categories? = runCatching {
            Gson().fromJson(json, Categories::class.java)
                ?.takeIf { list -> !list.paid.isNullOrEmpty() && !list.spending.isNullOrEmpty() }
        }.getOrNull()

        /** The list from last time, before the server has answered. */
        fun restore(prefs: PreferencesManager) {
            parse(prefs.categoriesJson)?.let { current = it }
        }

        suspend fun refresh(prefs: PreferencesManager): Categories = withContext(Dispatchers.IO) {
            runCatching {
                val url = prefs.serverUrl.trim().trimEnd('/') + "/api/v1/categories/types"
                client.newCall(Request.Builder().url(url).build()).execute().use { response ->
                    check(response.isSuccessful)
                    val json = response.body?.string()
                    parse(json)?.let {
                        current = it
                        prefs.categoriesJson = json
                    }
                }
            }
            current
        }

        private val client = OkHttpClient()
    }
}
