package com.expensetracker.companion.receiver

import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import com.expensetracker.companion.data.PreferencesManager
import com.google.gson.JsonObject
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import android.widget.Toast
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

class CategoryActionReceiver : BroadcastReceiver() {

    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS)
        .build()

    override fun onReceive(context: Context, intent: Intent) {
        val txnId = intent.getIntExtra(EXTRA_TXN_ID, -1)
        val notifId = intent.getIntExtra(EXTRA_NOTIFICATION_ID, txnId)
        val actionType = intent.getStringExtra(EXTRA_ACTION_TYPE) ?: ACTION_CATEGORIZE

        if (txnId <= 0) return

        // Dismiss the notification immediately for snappy user experience
        val notifManager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        notifManager.cancel(notifId)

        val prefs = PreferencesManager(context)
        val serverUrl = prefs.serverUrl.trim().trimEnd('/')

        // Without goAsync the process may be killed before the request is sent
        val pendingResult = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            var saved = false
            try {
                when (actionType) {
                    ACTION_SPLIT_HALF -> {
                        val amountInr = intent.getDoubleExtra(EXTRA_AMOUNT_INR, 0.0)
                        val myShare = amountInr / 2.0
                        val jsonPayload = JsonObject().apply {
                            addProperty("my_share_inr", myShare)
                            addProperty("ratio_label", "1/2")
                        }
                        val reqBody = jsonPayload.toString().toRequestBody("application/json; charset=utf-8".toMediaType())
                        val request = Request.Builder()
                            .url("$serverUrl/api/v1/transactions/$txnId/split")
                            .post(reqBody)
                            .build()
                        httpClient.newCall(request).execute().use { response ->
                            if (response.isSuccessful) {
                                saved = true
                                Log.i(TAG, "Successfully split txn #$txnId (1/2, my share ₹$myShare)")
                            } else {
                                Log.w(TAG, "Failed to split txn #$txnId: HTTP ${response.code}")
                            }
                        }
                    }
                    ACTION_DISMISS_NOT_EXPENSE -> {
                        val reqBody = "{}".toRequestBody("application/json; charset=utf-8".toMediaType())
                        val request = Request.Builder()
                            .url("$serverUrl/api/v1/categories/$txnId/dismiss-non-transactional")
                            .post(reqBody)
                            .build()
                        httpClient.newCall(request).execute().use { response ->
                            if (response.isSuccessful) {
                                saved = true
                                Log.i(TAG, "Successfully dismissed txn #$txnId as non-transactional and learned ignore rule")
                            } else {
                                Log.w(TAG, "Failed to dismiss txn #$txnId: HTTP ${response.code}")
                            }
                        }
                    }
                    ACTION_CATEGORIZE -> {
                        val category = intent.getStringExtra(EXTRA_CATEGORY) ?: return@launch
                        val jsonPayload = JsonObject().apply {
                            addProperty("category", category)
                            addProperty("remember", false)
                        }
                        val reqBody = jsonPayload.toString().toRequestBody("application/json; charset=utf-8".toMediaType())
                        val request = Request.Builder()
                            .url("$serverUrl/api/v1/categories/$txnId/assign")
                            .post(reqBody)
                            .build()
                        httpClient.newCall(request).execute().use { response ->
                            if (response.isSuccessful) {
                                saved = true
                                Log.i(TAG, "Successfully categorized txn #$txnId as '$category'.")
                            } else {
                                Log.w(TAG, "Failed to submit category: HTTP ${response.code}")
                            }
                        }
                    }
                    ACTION_MARK_REPAYMENT -> {
                        val reqBody = "{}".toRequestBody("application/json; charset=utf-8".toMediaType())
                        val request = Request.Builder()
                            .url("$serverUrl/api/v1/transactions/$txnId/repayment")
                            .post(reqBody)
                            .build()
                        httpClient.newCall(request).execute().use { response ->
                            if (response.isSuccessful) {
                                saved = true
                                Log.i(TAG, "Successfully marked txn #$txnId as repayment")
                            } else {
                                Log.w(TAG, "Failed to mark repayment #$txnId: HTTP ${response.code}")
                            }
                        }
                    }
                    ACTION_DISMISS_REPAYMENT -> {
                        val reqBody = "{}".toRequestBody("application/json; charset=utf-8".toMediaType())
                        val request = Request.Builder()
                            .url("$serverUrl/api/v1/transactions/$txnId/dismiss_repayment")
                            .post(reqBody)
                            .build()
                        httpClient.newCall(request).execute().use { response ->
                            if (response.isSuccessful) {
                                saved = true
                                Log.i(TAG, "Successfully dismissed repayment for txn #$txnId")
                            } else {
                                Log.w(TAG, "Failed to dismiss repayment #$txnId: HTTP ${response.code}")
                            }
                        }
                    }
                }
            } catch (e: Exception) {
                Log.e(TAG, "Network exception handling notification action ($actionType): ${e.message}")
            }
            if (!saved) {
                withContext(Dispatchers.Main) {
                    Toast.makeText(context, "Not saved: server unreachable. Set it on the dashboard.", Toast.LENGTH_LONG).show()
                }
            }
            pendingResult.finish()
        }
    }

    companion object {
        private const val TAG = "CategoryActionReceiver"
        const val EXTRA_TXN_ID = "extra_txn_id"
        const val EXTRA_CATEGORY = "extra_category"
        const val EXTRA_NOTIFICATION_ID = "extra_notification_id"
        const val EXTRA_ACTION_TYPE = "extra_action_type"
        const val EXTRA_AMOUNT_INR = "extra_amount_inr"

        const val ACTION_CATEGORIZE = "categorize"
        const val ACTION_SPLIT_HALF = "split_half"
        const val ACTION_DISMISS_NOT_EXPENSE = "dismiss_not_expense"
        const val ACTION_MARK_REPAYMENT = "mark_repayment"
        const val ACTION_DISMISS_REPAYMENT = "dismiss_repayment"
    }
}
