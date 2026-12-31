package com.expensetracker.companion

import com.expensetracker.companion.data.Categories
import com.expensetracker.companion.data.PreferencesManager
import com.expensetracker.companion.reminder.Reminder
import android.app.Application
import android.util.Log
import com.expensetracker.companion.worker.HeartbeatWorker
import com.expensetracker.companion.worker.OutboxWorker
import com.expensetracker.companion.worker.SyncWorker

class ExpenseCompanionApp : Application() {

    override fun onCreate() {
        super.onCreate()
        Log.i(TAG, "Starting Expense Companion Application...")

        Categories.restore(PreferencesManager(this))

        // Schedule periodic heartbeat telemetry worker
        HeartbeatWorker.schedulePeriodic(this)
        SyncWorker.schedulePeriodic(this)
        Reminder.schedule(this)

        // Trigger immediate check on app startup for any pending outbox rows
        OutboxWorker.enqueue(this)
    }

    companion object {
        private const val TAG = "ExpenseCompanionApp"
    }
}
