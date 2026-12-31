package com.expensetracker.companion.data

import com.google.gson.Gson
import com.google.gson.annotations.SerializedName
import com.google.gson.reflect.TypeToken
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

data class BillShare(
    @SerializedName("person_id") val personId: Int?,
    val name: String,
    @SerializedName("amount_inr") val amountInr: Double
)

data class Bill(
    @SerializedName("txn_id") val txnId: Int,
    @SerializedName("amount_inr") val amountInr: Double,
    val merchant: String,
    val date: String,
    val category: String?,
    val account: String?,
    @SerializedName("my_share_inr") val myShareInr: Double?,
    val people: List<BillShare> = emptyList()
)

data class TextLine(val text: String, val left: Int, val top: Int, val right: Int, val bottom: Int)

data class DraftPerson(
    val name: String,
    @SerializedName("amount_inr") val amountInr: Double,
    @SerializedName("is_me") val isMe: Boolean,
    val paid: Boolean?,
    @SerializedName("person_id") val personId: Int?,
    @SerializedName("match_name") val matchName: String?,
    val confirmed: Boolean
)

data class DraftPayer(
    val name: String,
    @SerializedName("person_id") val personId: Int?,
    @SerializedName("match_name") val matchName: String?,
    val confirmed: Boolean
)

/** A payment a split can be linked to. */
data class DraftMatch(
    @SerializedName("txn_id") val txnId: Int,
    val merchant: String,
    val date: String,
    @SerializedName("amount_inr") val amountInr: Double,
    val account: String?,
    val category: String?,
    @SerializedName("already_split") val alreadySplit: Boolean
)

/** What the server made of a screenshot. Nothing is saved until the user confirms. */
data class Draft(
    val app: String,
    val title: String?,
    @SerializedName("total_inr") val totalInr: Double,
    val day: String?,
    @SerializedName("payer_is_me") val payerIsMe: Boolean?,
    val payer: DraftPayer?,
    @SerializedName("my_share_inr") val myShareInr: Double?,
    val people: List<DraftPerson>,
    val match: DraftMatch?,
    val matches: List<DraftMatch>?,
    val warnings: List<String>
)

class SplitApi(prefs: PreferencesManager) {
    private val root = prefs.serverUrl.trim().trimEnd('/') + "/api/v1"
    private val base = "$root/splits"
    private val gson = Gson()

    /** Id and name of everyone with a balance, for saying who a repayment went to. */
    suspend fun people(): List<Pair<Int, String>> {
        val list = JSONObject(call(Request.Builder().url("$root/people"))).getJSONArray("people")
        return (0 until list.length()).map { list.getJSONObject(it).let { p -> p.getInt("id") to p.getString("name") } }
    }

    suspend fun repaid(personId: Int, txnId: Int) {
        post("$root/people/$personId/payment", mapOf("txn_id" to txnId))
    }

    suspend fun pending(): List<Bill> =
        gson.fromJson(call(Request.Builder().url("$base/pending")), object : TypeToken<List<Bill>>() {}.type)

    suspend fun bill(txnId: Int): Bill =
        gson.fromJson(call(Request.Builder().url("$base/$txnId")), Bill::class.java)

    /** txnId: the payment the split was opened from, if it was. */
    suspend fun read(lines: List<TextLine>, txnId: Int?): Draft =
        gson.fromJson(post("$base/read-screenshot", mapOf("lines" to lines, "txn_id" to txnId)), Draft::class.java)

    /** paid holds the positions of people already shown as having paid back. */
    suspend fun save(txnId: Int, myShare: Double, people: List<BillShare>, paid: Set<Int>?, carried: Boolean, category: String?) {
        post("$base/$txnId", mapOf("my_share_inr" to myShare, "carried" to carried, "category" to category, "people" to people.mapIndexed { i, it ->
            mapOf("person_id" to it.personId, "name" to it.name, "amount_inr" to it.amountInr,
                "paid" to paid?.contains(i))
        }))
    }

    suspend fun payments(): List<DraftMatch> =
        gson.fromJson(call(Request.Builder().url("$base/payments")), object : TypeToken<List<DraftMatch>>() {}.type)

    suspend fun justMe(txnId: Int, category: String? = null) {
        post("$base/$txnId/just-me", mapOf("category" to category))
    }

    suspend fun friendPaid(personId: Int?, name: String, myShare: Double, title: String, category: String, day: String?) {
        post("$base/friend-paid", mapOf(
            "person_id" to personId, "name" to name, "my_share_inr" to myShare,
            "title" to title, "category" to category, "day" to day))
    }

    private suspend fun post(url: String, body: Any): String = call(
        Request.Builder().url(url).post(gson.toJson(body).toRequestBody("application/json".toMediaType())))

    private suspend fun call(request: Request.Builder): String = withContext(Dispatchers.IO) {
        client.newCall(request.build()).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                // The server's own words explain a refused split
                val detail = runCatching { JSONObject(text).getString("detail") }.getOrNull()
                throw IOException(detail ?: "HTTP ${response.code}")
            }
            text
        }
    }

    private companion object {
        val client = OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(10, TimeUnit.SECONDS)
            .build()
    }
}
