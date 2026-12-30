package com.expensetracker.companion

import com.expensetracker.companion.receiver.SmsBroadcastReceiver
import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CardReceiptFilterTest {
    @Test
    fun cardPaymentReceiptsAreCaptured() {
        assertTrue(SmsBroadcastReceiver.isFinancialSms("We have received a payment of INR 900 for credit card ending 1111."))
        assertTrue(SmsBroadcastReceiver.isFinancialSms("Your payment of Rs 900.00 for your Sample Credit Card was successful."))
        assertFalse(SmsBroadcastReceiver.isFinancialSms("Get a Sample Credit Card with Rs 900 joining gift."))
    }

    @Test
    fun locationUsesTheFieldNamesTheServerReads() {
        val sent = JsonParser.parseString(SmsBroadcastReceiver.locationJson(12.5, 77.25)).asJsonObject
        assertEquals(setOf("lat", "lon"), sent.keySet())
        assertEquals(77.25, sent.get("lon").asDouble, 0.0)
    }

    @Test
    fun upiDebitWithoutACurrencySignIsCaptured() {
        assertTrue(SmsBroadcastReceiver.isFinancialSms("Dear UPI user A/C X1111 debited by 40.00 on date 05Dec26 trf to SAMPLE TRUST Refno 600000000041"))
    }
}
