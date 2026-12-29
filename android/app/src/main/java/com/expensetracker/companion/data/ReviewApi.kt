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

    suspend fun notAnExpense(id: Int) = post("$base/api/v1/categories/$id/dismiss-non-transactional", "{}")

    private suspend fun post(url: String, json: String) {
        call(Request.Builder().url(url).post(json.toRequestBody("application/json".toMediaType())))
    }

    private suspend fun call(request: Request.Builder): String = withContext(Dispatchers.IO) {
        client.newCall(request.build()).execute().use { response ->
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}")
            response.body?.string().orEmpty()
        }
    }

    private companion object {
        val client = OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(10, TimeUnit.SECONDS)
            .build()
    }
}
