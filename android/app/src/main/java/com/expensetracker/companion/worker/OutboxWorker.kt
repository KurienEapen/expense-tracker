package com.expensetracker.companion.worker

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.work.*
import com.expensetracker.companion.data.PreferencesManager
import com.expensetracker.companion.data.local.AppDatabase
import com.expensetracker.companion.data.security.CryptoUtils
import com.expensetracker.companion.receiver.CategoryActionReceiver
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.Locale
import java.util.concurrent.TimeUnit

class OutboxWorker(
    appContext: Context,
    workerParams: WorkerParameters
) : CoroutineWorker(appContext, workerParams) {

    override suspend fun doWork(): Result {
        syncOutboxDirect(applicationContext)
        val remaining = AppDatabase.getDatabase(applicationContext).outboxDao().getPendingCount()
        // Anything left over (including after a partly successful run) is tried again
        return if (remaining > 0 && runAttemptCount < 20) {
            Result.retry()
        } else {
            Result.success()
        }
    }

    companion object {
        private const val TAG = "OutboxWorker"
        private const val UNIQUE_WORK_NAME = "expense_outbox_sync_work"
        private const val CHANNEL_ID = "expense_ambiguity_channel"

        // The periodic, on-capture and manual syncs must not send the same rows at once
        private val syncLock = Mutex()

        suspend fun syncOutboxDirect(context: Context): Int = syncLock.withLock { syncOnce(context) }

        private suspend fun syncOnce(context: Context): Int {
            val db = AppDatabase.getDatabase(context)
            val prefs = PreferencesManager(context)
            val httpClient = OkHttpClient.Builder()
                .connectTimeout(10, TimeUnit.SECONDS)
                .readTimeout(15, TimeUnit.SECONDS)
                .build()

            var totalSynced = 0
            // One pass over the queue, so a message the server rejects cannot block the rest
            val pendingItems = db.outboxDao().getPending(limit = 2000)

                val serverUrl = prefs.serverUrl.trim().trimEnd('/')
                val deviceId = prefs.deviceId.trim()
                val deviceSecret = prefs.deviceSecret.trim()

                for (item in pendingItems) {
                    val jsonPayload = JsonObject().apply {
                        addProperty("idempotency_key", item.idempotencyKey)
                        addProperty("source", item.source)
                        addProperty("sender", item.sender)
                        if (item.appPackage != null) {
                            addProperty("app_package", item.appPackage)
                        } else {
                            add("app_package", null)
                        }
                        addProperty("body", item.body)
                        addProperty("received_at_ms", item.receivedAtMs)
                        addProperty("device_tz", item.deviceTz)
                        if (item.locationJson != null) {
                            try {
                                add("location", JsonParser.parseString(item.locationJson))
                            } catch (e: Exception) {
                                add("location", null)
                            }
                        } else {
                            add("location", null)
                        }
                        if (item.ocrConfidence != null) {
                            addProperty("ocr_confidence", item.ocrConfidence)
                        } else {
                            add("ocr_confidence", null)
                        }
                        addProperty("app_version", item.appVersion)
                    }

                    val rawBody = jsonPayload.toString()
                    val nowSeconds = System.currentTimeMillis() / 1000
                    val signature = CryptoUtils.calculateHmac(deviceSecret, nowSeconds.toString(), rawBody)

                    val request = Request.Builder()
                        .url("$serverUrl/api/v1/ingest")
                        .header("X-Device-Id", deviceId)
                        .header("X-Timestamp", nowSeconds.toString())
                        .header("X-Signature", signature)
                        .header("Content-Type", "application/json")
                        .post(rawBody.toRequestBody("application/json; charset=utf-8".toMediaType()))
                        .build()

                    try {
                        httpClient.newCall(request).execute().use { response ->
                            if (response.isSuccessful) {
                                val respBodyStr = response.body?.string()
                                db.outboxDao().deleteById(item.id)
                                prefs.lastSyncAtMs = System.currentTimeMillis()
                                totalSynced++
                                Log.d(TAG, "Synced message ${item.id} (status: ${response.code})")

                                // If ambiguous, split candidate, or amount >= 500, trigger actionable notification
                                if (!respBodyStr.isNullOrEmpty()) {
                                    try {
                                        val respJson = JsonParser.parseString(respBodyStr).asJsonObject
                                        val needsReview = respJson.get("needs_review")?.asBoolean ?: false
                                        val isSplitCandidate = respJson.get("is_split_candidate")?.asBoolean ?: false
                                        val isRepaymentCandidate = respJson.get("is_repayment_candidate")?.asBoolean ?: false
                                        val counterparty = respJson.get("counterparty")?.let { if (it.isJsonNull) null else it.asString }
                                        val txnId = respJson.get("parsed_transaction_id")?.let { if (it.isJsonNull) -1 else it.asInt } ?: -1
                                        val merchant = respJson.get("merchant")?.let { if (it.isJsonNull) null else it.asString } ?: "Expense"
                                        val amountInr = respJson.get("amount_inr")?.let { if (it.isJsonNull) null else it.asDouble }
                                        val category = respJson.get("category")?.let { if (it.isJsonNull) null else it.asString }
                                        val locationName = respJson.get("location_name")?.let { if (it.isJsonNull) null else it.asString }

                                        if (isRepaymentCandidate && txnId > 0 && amountInr != null) {
                                            showRepaymentNotification(
                                                context = context,
                                                txnId = txnId,
                                                counterparty = counterparty ?: merchant,
                                                amountInr = amountInr
                                            )
                                        } else {
                                            val shouldNotify = needsReview || isSplitCandidate
                                            if (shouldNotify && txnId > 0 && amountInr != null) {
                                                showExpenseNotification(
                                                    context = context,
                                                    txnId = txnId,
                                                    merchant = merchant,
                                                    amountInr = amountInr,
                                                    category = category,
                                                    needsReview = needsReview,
                                                    isSplitCandidate = isSplitCandidate,
                                                    locationName = locationName
                                                )
                                            }
                                        }
                                    } catch (e: Exception) {
                                        Log.w(TAG, "Error checking expense review notification: ${e.message}")
                                    }
                                }
                            } else if (response.code == 401 || response.code == 403) {
                                Log.e(TAG, "Authentication failed with server: ${response.code} ${response.message}")
                                return totalSynced
                            } else if (response.code == 400 || response.code == 413 || response.code == 422) {
                                Log.w(TAG, "Server rejected message ${item.id} (${response.code}), moving on")
                            } else {
                                Log.w(TAG, "Server returned error: ${response.code}")
                                return totalSynced
                            }
                            Unit
                        }
                    } catch (e: Exception) {
                        Log.e(TAG, "Network exception syncing outbox: ${e.message}")
                        return totalSynced
                    }
                }
            return totalSynced
        }

        private fun showExpenseNotification(
            context: Context,
            txnId: Int,
            merchant: String,
            amountInr: Double,
            category: String?,
            needsReview: Boolean,
            isSplitCandidate: Boolean,
            locationName: String? = null
        ) {
            val notifManager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    "Expense Actions & Split Alerts",
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = "Prompts for quick 1-tap bill split, category review, or non-expense dismissal"
                }
                notifManager.createNotificationChannel(channel)
            }

            // Pending intent to open app when tapping notification body
            val openAppIntent = Intent(context, com.expensetracker.companion.ui.MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
                putExtra("open_txn_id", txnId)
            }
            val openPendingIntent = PendingIntent.getActivity(
                context,
                txnId * 10,
                openAppIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )

            // Helper to build action buttons
            fun buildAction(
                label: String,
                actionType: String,
                categoryVal: String? = null,
                reqCode: Int
            ): NotificationCompat.Action {
                val intent = Intent(context, CategoryActionReceiver::class.java).apply {
                    putExtra(CategoryActionReceiver.EXTRA_TXN_ID, txnId)
                    putExtra(CategoryActionReceiver.EXTRA_ACTION_TYPE, actionType)
                    putExtra(CategoryActionReceiver.EXTRA_AMOUNT_INR, amountInr)
                    putExtra(CategoryActionReceiver.EXTRA_NOTIFICATION_ID, txnId)
                    if (categoryVal != null) {
                        putExtra(CategoryActionReceiver.EXTRA_CATEGORY, categoryVal)
                    }
                }
                val pendingIntent = PendingIntent.getBroadcast(
                    context,
                    reqCode + (txnId * 100),
                    intent,
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
                )
                return NotificationCompat.Action.Builder(0, label, pendingIntent).build()
            }

            val formattedAmount = String.format(Locale.getDefault(), "₹%.2f", amountInr)
            val title = "$formattedAmount at $merchant"

            val subText = when {
                isSplitCandidate && needsReview -> "Split candidate • Needs review"
                isSplitCandidate -> "Split candidate? Tap ½ Split or dismiss:"
                needsReview -> "Uncategorized expense. Tap category or dismiss:"
                else -> "${category ?: "Expense"} • Tap to split or dismiss:"
            }

            val builder = NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle(title)
                .setContentText(subText)
                .setContentIntent(openPendingIntent)
                .setAutoCancel(true)
                .setPriority(NotificationCompat.PRIORITY_HIGH)

            if (!locationName.isNullOrBlank()) {
                builder.setSubText(locationName)
            }

            // Action 1: Half Split (always useful for amounts >= 500 or split candidates)
            builder.addAction(
                buildAction("½ Split", CategoryActionReceiver.ACTION_SPLIT_HALF, null, 1)
            )

            // Action 2: Not an Expense (dismiss & ignore future bank noise)
            builder.addAction(
                buildAction("❌ Not Expense", CategoryActionReceiver.ACTION_DISMISS_NOT_EXPENSE, null, 2)
            )

            // Action 3: Quick Category if needsReview, or Open/Review
            if (needsReview) {
                builder.addAction(
                    buildAction("🍔 Dining", CategoryActionReceiver.ACTION_CATEGORIZE, "Food & Dining", 3)
                )
            } else {
                builder.addAction(
                    NotificationCompat.Action.Builder(
                        0,
                        "🏷️ Review",
                        openPendingIntent
                    ).build()
                )
            }

            notifManager.notify(txnId, builder.build())
        }

        private fun showRepaymentNotification(
            context: Context,
            txnId: Int,
            counterparty: String,
            amountInr: Double
        ) {
            val notifManager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    "Expense Reviews & Repayments",
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = "Alerts for reviewing expenses, splits, and incoming repayments"
                    enableLights(true)
                    enableVibration(true)
                }
                notifManager.createNotificationChannel(channel)
            }

            val openIntent = Intent(context, com.expensetracker.companion.ui.MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
            val openPendingIntent = PendingIntent.getActivity(
                context,
                txnId,
                openIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )

            fun buildAction(label: String, actionType: String, reqCode: Int): NotificationCompat.Action {
                val intent = Intent(context, CategoryActionReceiver::class.java).apply {
                    putExtra(CategoryActionReceiver.EXTRA_TXN_ID, txnId)
                    putExtra(CategoryActionReceiver.EXTRA_ACTION_TYPE, actionType)
                    putExtra(CategoryActionReceiver.EXTRA_AMOUNT_INR, amountInr)
                    putExtra(CategoryActionReceiver.EXTRA_NOTIFICATION_ID, txnId)
                }
                val pendingIntent = PendingIntent.getBroadcast(
                    context,
                    reqCode + (txnId * 100),
                    intent,
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
                )
                return NotificationCompat.Action.Builder(0, label, pendingIntent).build()
            }

            val formattedAmount = String.format(Locale.getDefault(), "₹%.2f", amountInr)
            val title = "💰 $formattedAmount from $counterparty"
            val text = "Received via UPI. Mark as a repayment for shared expenses?"

            val builder = NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle(title)
                .setContentText(text)
                .setContentIntent(openPendingIntent)
                .setAutoCancel(true)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .addAction(buildAction("✅ Mark Repayment", CategoryActionReceiver.ACTION_MARK_REPAYMENT, 10))
                .addAction(buildAction("Personal Transfer", CategoryActionReceiver.ACTION_DISMISS_REPAYMENT, 11))

            notifManager.notify(txnId, builder.build())
        }

        fun enqueue(context: Context) {
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build()

            val workRequest = OneTimeWorkRequestBuilder<OutboxWorker>()
                .setConstraints(constraints)
                .setBackoffCriteria(
                    BackoffPolicy.EXPONENTIAL,
                    15,
                    TimeUnit.SECONDS
                )
                .build()

            WorkManager.getInstance(context).enqueueUniqueWork(
                UNIQUE_WORK_NAME,
                ExistingWorkPolicy.REPLACE,
                workRequest
            )
        }
    }
}
