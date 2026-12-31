package com.expensetracker.companion

import com.expensetracker.companion.data.Categories
import com.expensetracker.companion.data.ReviewApi
import com.expensetracker.companion.data.model.UnreviewedTransaction
import com.expensetracker.companion.reminder.ReviewRules
import com.expensetracker.companion.reminder.SplitMath
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId

class ReviewRulesTest {
    private val zone = ZoneId.of("Asia/Kolkata")
    private val day = LocalDate.of(2026, 12, 29)

    private fun txn(id: Int, utc: String, type: String = "debit") = UnreviewedTransaction(
        id, 100.0, "Shop", null, "ICICI", null, null, utc, null, null, type)

    @Test
    fun reminderIsTonightUntilItHasFired() {
        val evening = LocalDateTime.of(2026, 12, 29, 18, 0)
        assertEquals(day.atTime(21, 30), ReviewRules.nextReminder(evening, day.minusDays(1)))
        assertEquals(day.plusDays(1).atTime(21, 30), ReviewRules.nextReminder(evening.withHour(22), day))
    }

    @Test
    fun todayIncludesLastNightAfterTheReminderAndSkipsMoneyReceived() {
        val since = ReviewRules.windowStartMs(day, zone)
        // 21:45 and 21:15 India time on the 28th, then midday on the 29th
        val (today, older) = ReviewRules.split(listOf(
            txn(1, "2026-12-28T16:15:00"), txn(2, "2026-12-28T15:45:00"),
            txn(3, "2026-12-29T06:30:00.123456"), txn(4, "2026-12-29T06:30:00", "credit")), since)
        assertEquals(listOf(1, 3), today.map { it.id })
        assertEquals(listOf(2), older.map { it.id })
    }

    @Test
    fun equalSharesKeepTheOddPaiseWithTheUser() {
        assertEquals(333.34 to 333.33, SplitMath.equal(1000.0, 2))
    }

    @Test
    fun titleGivesAmountAndCount() {
        assertEquals("₹907 to sort · 1 expense", ReviewRules.title(1, 907.0))
        assertEquals("₹2,430 to sort · 3 expenses", ReviewRules.title(3, 2430.0))
    }

    @Test
    fun ownNameIsShownAndTheBankNameKept() {
        val json = """{"id":1,"amount_inr":212.0,"merchant_clean":"Mr Sample Driver"}"""
        val gson = com.google.gson.Gson()
        val type = com.expensetracker.companion.data.model.UnreviewedTransaction::class.java
        val plain = gson.fromJson(json, type)
        assertEquals("Mr Sample Driver", plain.displayMerchant)
        assertEquals("Rapido", plain.copy(ownName = "Rapido").displayMerchant)
        assertEquals("Mr Sample Driver", plain.copy(ownName = "Rapido").bankName)
        assertEquals("No name", plain.copy(merchantClean = null).displayMerchant)
    }

    @Test
    fun aCategoryListOnlyCountsWhenItIsWhole() {
        val list = Categories.parse("""{"paid":[{"value":"","label":"Spending"}],"spending":["Grocery","Pets"],"income":[]}""")
        assertEquals(listOf("Grocery", "Pets"), list?.spending)
        listOf(null, "", "{}", "<html>", """{"paid":[],"spending":["Pets"]}""", """{"spending":["Pets"]}""")
            .forEach { assertEquals(null, Categories.parse(it)) }
    }

    @Test
    fun theServersReasonIsShownOnlyWhenItGaveOneInWords() {
        assertEquals("Grocery is already in the list", ReviewApi.refusal(400, """{"detail":"Grocery is already in the list"}"""))
        assertEquals(null, ReviewApi.refusal(422, """{"detail":[{"msg":"field required"}]}"""))
        assertEquals(null, ReviewApi.refusal(500, """{"detail":"boom"}"""))
        assertEquals(null, ReviewApi.refusal(400, "<html>"))
    }
}
