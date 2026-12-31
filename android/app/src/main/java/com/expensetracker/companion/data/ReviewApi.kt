package com.expensetracker.companion.data

import com.expensetracker.companion.data.model.UnreviewedTransaction
import com.google.gson.Gson
import com.google.gson.JsonObject
import com.google.gson.reflect.TypeToken
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** The server answered, and said no: [message] is for the user. */
class RefusedException(message: String) : IOException(message)

/** The few server calls the review screen and reminder need. All throw on failure. */
class ReviewApi(prefs: PreferencesManager) {
    private val base = prefs.serverUrl.trim().trimEnd('/')

    suspend fun unreviewed(): List<UnreviewedTransaction> {
        val body = call(Request.Builder().url("$base/api/v1/categories/unreviewed?limit=500"))
        return Gson().fromJson(body, object : TypeToken<List<UnreviewedTransaction>>() {}.type)
    }

    /** Files one entry. The merchant is remembered only when the user ticked the box. */
    suspend fun assign(id: Int, category: String, remember: Boolean) {
        val json = JsonObject().apply {
            addProperty("category", category)
            addProperty("remember", remember)
        }
        post("$base/api/v1/categories/$id/assign", json.toString())
    }

    /** Adds a category to the list the website and the phone share. Returns its name as listed. */
    suspend fun addCategory(name: String): String {
        val json = JsonObject().apply { addProperty("name", name) }
        val body = call(Request.Builder().url("$base/api/v1/categories")
            .post(json.toString().toRequestBody("application/json".toMediaType())))
        return Gson().fromJson(body, JsonObject::class.java).get("name").asString
    }

    /** A name and a note for this one entry. Returns it with the category that name usually has. */
    suspend fun details(id: Int, name: String, note: String): UnreviewedTransaction {
        val json = JsonObject().apply {
            addProperty("name", name)
            addProperty("note", note)
        }
        val body = call(Request.Builder().url("$base/api/v1/transactions/$id/details")
            .put(json.toString().toRequestBody("application/json".toMediaType())))
        return Gson().fromJson(body, UnreviewedTransaction::class.java)
    }

    /** Names typed before, then known businesses. */
    suspend fun names(): List<String> {
        val body = call(Request.Builder().url("$base/api/v1/transactions/names"))
        return Gson().fromJson(body, object : TypeToken<List<String>>() {}.type)
    }

    suspend fun notAnExpense(id: Int) = post("$base/api/v1/categories/$id/dismiss-non-transactional", "{}")

    private suspend fun post(url: String, json: String) {
        call(Request.Builder().url(url).post(json.toRequestBody("application/json".toMediaType())))
    }

    private suspend fun call(request: Request.Builder): String = withContext(Dispatchers.IO) {
        client.newCall(request.build()).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                refusal(response.code, body)?.let { throw RefusedException(it) }
                throw IOException("HTTP ${response.code}")
            }
            body
        }
    }

    companion object {
        /** The server's own reason, where it gave one in words. */
        fun refusal(code: Int, body: String): String? = if (code !in listOf(400, 409, 422)) null else runCatching {
            Gson().fromJson(body, JsonObject::class.java).get("detail").takeIf { it.isJsonPrimitive }?.asString
        }.getOrNull()

        private val client = OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(10, TimeUnit.SECONDS)
            .build()
    }
}
