package com.expensetracker.companion

import com.expensetracker.companion.receiver.SmsBroadcastReceiver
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
    fun upiDebitWithoutACurrencySignIsCaptured() {
        assertTrue(SmsBroadcastReceiver.isFinancialSms("Dear UPI user A/C X1111 debited by 40.00 on date 05Dec26 trf to SAMPLE TRUST Refno 600000000041"))
    }
}
