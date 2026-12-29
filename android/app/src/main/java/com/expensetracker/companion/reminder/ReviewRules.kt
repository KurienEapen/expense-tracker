package com.expensetracker.companion.reminder

import com.expensetracker.companion.data.model.UnreviewedTransaction
import java.text.NumberFormat
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.util.Locale

/** When the evening reminder fires and which expenses it covers. */
object ReviewRules {
    val REMINDER_TIME: LocalTime = LocalTime.of(21, 30)

    /** Tonight, unless tonight's has already fired. A time already past fires at once. */
    fun nextReminder(now: LocalDateTime, lastFired: LocalDate?): LocalDateTime {
        val today = now.toLocalDate()
        val day = if (lastFired == today) today.plusDays(1) else today
        return day.atTime(REMINDER_TIME)
    }

    /** "Today" starts at last evening's reminder, so late payments are not skipped. */
    fun windowStartMs(today: LocalDate, zone: ZoneId): Long =
        today.minusDays(1).atTime(REMINDER_TIME).atZone(zone).toInstant().toEpochMilli()

    fun epochMs(utc: String?): Long = try {
        LocalDateTime.parse(utc!!.removeSuffix("Z")).toInstant(ZoneOffset.UTC).toEpochMilli()
    } catch (e: Exception) {
        0L
    }

    /** Money paid out, split into (since the window opened, older). Money received is not asked about. */
    fun split(all: List<UnreviewedTransaction>, sinceMs: Long): Pair<List<UnreviewedTransaction>, List<UnreviewedTransaction>> =
        all.filter { it.transactionType != "credit" }.partition { epochMs(it.transactedAtUtc) >= sinceMs }

    fun rupees(amount: Double): String {
        val format = NumberFormat.getCurrencyInstance(Locale("en", "IN"))
        val whole = amount == Math.floor(amount)
        format.minimumFractionDigits = if (whole) 0 else 2
        format.maximumFractionDigits = if (whole) 0 else 2
        return format.format(amount)
    }

    /** Short enough not to be cut off in a collapsed notification. */
    fun title(count: Int, total: Double): String =
        "${rupees(total)} to sort · $count ${if (count == 1) "expense" else "expenses"}"
}
