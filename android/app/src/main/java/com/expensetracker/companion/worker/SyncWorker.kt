package com.expensetracker.companion.worker

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.work.*
import com.expensetracker.companion.data.PreferencesManager
import com.expensetracker.companion.data.local.AppDatabase
import java.util.concurrent.TimeUnit

/**
 * Every 15 minutes: send anything still queued, and say so if capture or sync has gone quiet.
 * Runs without a network constraint so that the warning still appears when offline.
 */
class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val prefs = PreferencesManager(applicationContext)
        OutboxWorker.syncOutboxDirect(applicationContext)
        val waiting = AppDatabase.getDatabase(applicationContext).outboxDao().getPendingCount()

        val now = System.currentTimeMillis()
        if (prefs.lastSyncAtMs == 0L) prefs.lastSyncAtMs = now
        if (prefs.lastCaptureAtMs == 0L) prefs.lastCaptureAtMs = now

        val problem = when {
            waiting > 0 && now - prefs.lastSyncAtMs > TimeUnit.HOURS.toMillis(6) ->
                "$waiting messages are waiting. The server has not answered for over 6 hours."
            now - prefs.lastCaptureAtMs > TimeUnit.DAYS.toMillis(3) ->
                "No bank message captured for 3 days. Check SMS and notification access."
            else -> null
        }
        // At most one warning a day
        if (problem != null && now - prefs.lastAlertAtMs > TimeUnit.DAYS.toMillis(1)) {
            warn(problem)
            prefs.lastAlertAtMs = now
        }
        return Result.success()
    }

    private fun warn(text: String) {
        val manager = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL_ID, "Capture health", NotificationManager.IMPORTANCE_DEFAULT)
            )
        }
        val open = PendingIntent.getActivity(
            applicationContext, 0,
            Intent(applicationContext, com.expensetracker.companion.ui.MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        manager.notify(
            NOTIFICATION_ID,
            NotificationCompat.Builder(applicationContext, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.ic_dialog_alert)
                .setContentTitle("Expense capture needs a look")
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setContentIntent(open)
                .setAutoCancel(true)
                .build()
        )
    }

    companion object {
        private const val CHANNEL_ID = "expense_capture_health"
        private const val NOTIFICATION_ID = 900_001

        fun schedulePeriodic(context: Context) {
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                "expense_periodic_sync_work",
                ExistingPeriodicWorkPolicy.KEEP,
                PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES).build()
            )
        }
    }
}
