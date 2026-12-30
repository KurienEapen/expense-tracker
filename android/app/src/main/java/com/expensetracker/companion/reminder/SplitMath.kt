package com.expensetracker.companion.reminder

import kotlin.math.roundToLong

object SplitMath {
    /** Equal shares between the user and [others]; the odd paise stay with the user. Returns (mine, each). */
    fun equal(total: Double, others: Int): Pair<Double, Double> {
        val paise = (total * 100).roundToLong()
        val each = paise / (others + 1)
        return (paise - each * others) / 100.0 to each / 100.0
    }
}
