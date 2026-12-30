package com.expensetracker.companion.reminder

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import androidx.work.BackoffPolicy
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.expensetracker.companion.R
import com.expensetracker.companion.data.PreferencesManager
import com.expensetracker.companion.data.Bill
import com.expensetracker.companion.data.ReviewApi
import com.expensetracker.companion.data.SplitApi
import com.expensetracker.companion.data.model.UnreviewedTransaction
import com.expensetracker.companion.receiver.CategoryActionReceiver
import com.expensetracker.companion.ui.ReviewActivity
import com.expensetracker.companion.ui.SplitActivity
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.util.concurrent.TimeUnit

private const val ACTION_REMIND = "com.expensetracker.companion.REMIND"
private const val STATE = "evening_reminder"
private const val LAST_FIRED = "last_fired"

object Reminder {
    const val CHANNEL = "daily_review"
    const val NOTIFICATION_ID = 2130

    /** Safe to call any time: it replaces the one pending alarm. */
    fun schedule(context: Context) {
        val last = context.getSharedPreferences(STATE, Context.MODE_PRIVATE).getString(LAST_FIRED, null)
        val at = ReviewRules.nextReminder(LocalDateTime.now(), last?.let(LocalDate::parse))
        val intent = Intent(context, ReminderReceiver::class.java).setAction(ACTION_REMIND)
        val pending = PendingIntent.getBroadcast(
            context, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val alarms = context.getSystemService(AlarmManager::class.java)
        val atMs = at.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
        // Exact when Android allows it (e.g. battery-exempt); otherwise it can drift up to an hour
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S || alarms.canScheduleExactAlarms()) {
            alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pending)
        } else {
            alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMs, pending)
        }
    }

    /** Bills still to be split, with a shortcut to add the screenshot. */
    fun showSplits(context: Context, bills: List<Bill>, toSort: Int, sinceMs: Long) {
        val count = if (bills.size == 1) "1 bill to split" else "${bills.size} bills to split"
        val title = if (toSort > 0) "$count · $toSort to sort" else count
        val lines = NotificationCompat.InboxStyle().setBigContentTitle(title)
        bills.take(5).forEach { lines.addLine("${ReviewRules.rupees(it.amountInr)}  ·  ${it.merchant}") }
        val open = openReview(context, sinceMs)
        val pick = PendingIntent.getActivity(
            context, NOTIFICATION_ID + 1,
            Intent(context, SplitActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                .putExtra(SplitActivity.EXTRA_PICK, true),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        post(context, base(context)
            .setContentTitle(title)
            .setContentText("Tap to go through them")
            .setStyle(lines)
            .setContentIntent(open)
            .addAction(0, "Add screenshot", pick)
            .addAction(0, "Open", open))
    }

    fun show(context: Context, today: List<UnreviewedTransaction>, older: Int, sinceMs: Long) {
        val open = openReview(context, sinceMs)
        val title = ReviewRules.title(today.size, today.sumOf { it.amountInr })
        val lines = NotificationCompat.InboxStyle()
        today.take(5).forEach { lines.addLine("${ReviewRules.rupees(it.amountInr)}  ·  ${it.displayMerchant}") }
        val more = listOfNotNull(
            (today.size - 5).takeIf { it > 0 }?.let { "+$it more today" },
            older.takeIf { it > 0 }?.let { "$it older" })
        if (more.isNotEmpty()) lines.addLine(more.joinToString(" · "))

        val builder = base(context)
            .setContentTitle(title)
            .setContentIntent(open)

        val only = today.singleOrNull()
        if (only == null) {
            builder.setContentText("Tap to give them a category")
                .setStyle(lines.setBigContentTitle(title))
                .addAction(0, "Sort now", open)
        } else {
            // One expense can be filed straight from the notification
            val category = only.suggestedCategory ?: "Food & Dining"
            builder.setContentText(only.displayMerchant)
                .addAction(0, if (category == "Food & Dining") "Food" else category, file(context, only.id, category))
                .addAction(0, "Other…", open)
        }
        post(context, builder)
    }

    fun showUnreachable(context: Context) {
        post(context, base(context)
            .setContentTitle("Couldn't check today's expenses")
            .setContentText("The Passbook server didn't answer.")
            .setSilent(true)
            .setContentIntent(openReview(context, 0L)))
    }

    private fun file(context: Context, txnId: Int, category: String): PendingIntent = PendingIntent.getBroadcast(
        context, NOTIFICATION_ID,
        Intent(context, CategoryActionReceiver::class.java)
            .setAction(CategoryActionReceiver.ACTION_CATEGORIZE)
            .putExtra(CategoryActionReceiver.EXTRA_TXN_ID, txnId)
            .putExtra(CategoryActionReceiver.EXTRA_CATEGORY, category)
            .putExtra(CategoryActionReceiver.EXTRA_NOTIFICATION_ID, NOTIFICATION_ID),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

    private fun openReview(context: Context, sinceMs: Long): PendingIntent = PendingIntent.getActivity(
        context, NOTIFICATION_ID,
        Intent(context, ReviewActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(ReviewActivity.EXTRA_SINCE_MS, sinceMs),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

    private fun base(context: Context) = NotificationCompat.Builder(context, CHANNEL)
        .setSmallIcon(R.drawable.ic_stat_rupee)
        .setColor(ContextCompat.getColor(context, R.color.primary))
        .setCategory(NotificationCompat.CATEGORY_REMINDER)
        .setAutoCancel(true)

    private fun post(context: Context, builder: NotificationCompat.Builder) {
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(
            CHANNEL, "Evening reminder", NotificationManager.IMPORTANCE_DEFAULT
        ).apply { description = "One summary at 9:30 pm when the day has unsorted expenses" })
        manager.notify(NOTIFICATION_ID, builder.build())
    }
}

/** Fires at 9:30 pm, and re-arms after a restart or an app update. */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == ACTION_REMIND) {
            context.getSharedPreferences(STATE, Context.MODE_PRIVATE).edit()
                .putString(LAST_FIRED, LocalDate.now().toString()).apply()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "evening_reminder", ExistingWorkPolicy.REPLACE,
                OneTimeWorkRequestBuilder<ReminderWorker>()
                    .setBackoffCriteria(BackoffPolicy.LINEAR, 15, TimeUnit.MINUTES)
                    .build())
        }
        Reminder.schedule(context)
    }
}

class ReminderWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val context = applicationContext
        val all = try {
            ReviewApi(PreferencesManager(context)).unreviewed()
        } catch (e: Exception) {
            if (runAttemptCount < 2) return Result.retry()
            Reminder.showUnreachable(context)
            return Result.success()
        }
        val since = ReviewRules.windowStartMs(LocalDate.now(), ZoneId.systemDefault())
        val (today, older) = ReviewRules.split(all, since)
        // An older server without splits must not stop the reminder
        val bills = runCatching { SplitApi(PreferencesManager(context)).pending() }.getOrDefault(emptyList())
        if (bills.isNotEmpty()) Reminder.showSplits(context, bills, today.size, since)
        else if (today.isNotEmpty()) Reminder.show(context, today, older.size, since)
        return Result.success()
    }
}
