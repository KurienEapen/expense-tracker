package com.expensetracker.companion.data

import android.content.Context
import android.content.SharedPreferences

class PreferencesManager(context: Context) {

    private val prefs: SharedPreferences = context.getSharedPreferences(
        "expense_companion_prefs",
        Context.MODE_PRIVATE
    )

    var serverUrl: String
        get() = prefs.getString(KEY_SERVER_URL, "http://127.0.0.1:8000") ?: "http://127.0.0.1:8000"
        set(value) = prefs.edit().putString(KEY_SERVER_URL, value.trimEnd('/')).apply()

    var deviceId: String
        get() = prefs.getString(KEY_DEVICE_ID, "pixel-companion-01") ?: "pixel-companion-01"
        set(value) = prefs.edit().putString(KEY_DEVICE_ID, value.trim()).apply()

    var deviceSecret: String
        get() = prefs.getString(KEY_DEVICE_SECRET, "dev_secret_change_in_production_32bytes") ?: "dev_secret_change_in_production_32bytes"
        set(value) = prefs.edit().putString(KEY_DEVICE_SECRET, value.trim()).apply()

    var senderWhitelist: String
        get() = prefs.getString(
            KEY_SENDER_WHITELIST,
            "HDFCBK,ICICIB,SBICRD,AXISBK,JUPITR,SCAPIA,HSBCIN,FEDBNK,INDUSB,KOTAKB,PLUXEE,SODEXO,ONECRD,FIMONEY,CRED,PAYTM,AMZPAY,IDFCFB,RBLBNK,YESBNK,CITIBK,SCBL,TATAPAY,AIRTEL,POSTPE,SLICEC,UNI"
        ) ?: ""
        set(value) = prefs.edit().putString(KEY_SENDER_WHITELIST, value).apply()

    var appWhitelist: String
        get() = prefs.getString(
            KEY_APP_WHITELIST,
            "com.google.android.apps.nbu.paisa.user,com.phonepe.app,in.org.npci.upiapp"
        ) ?: ""
        set(value) = prefs.edit().putString(KEY_APP_WHITELIST, value).apply()

    var collectionStartDate: String
        get() = prefs.getString(KEY_COLLECTION_START_DATE, "2026-11-01") ?: "2026-11-01"
        set(value) = prefs.edit().putString(KEY_COLLECTION_START_DATE, value.trim()).apply()

    /** The category list as the server last sent it. */
    var categoriesJson: String?
        get() = prefs.getString("categories_json", null)
        set(value) = prefs.edit().putString("categories_json", value).apply()

    var lastCaptureAtMs: Long
        get() = prefs.getLong("last_capture_at_ms", 0L)
        set(value) = prefs.edit().putLong("last_capture_at_ms", value).apply()

    var lastSyncAtMs: Long
        get() = prefs.getLong("last_sync_at_ms", 0L)
        set(value) = prefs.edit().putLong("last_sync_at_ms", value).apply()

    var lastAlertAtMs: Long
        get() = prefs.getLong("last_alert_at_ms", 0L)
        set(value) = prefs.edit().putLong("last_alert_at_ms", value).apply()

    fun getCollectionStartDateEpochMs(): Long {
        return try {
            val parts = collectionStartDate.split("-")
            val year = parts[0].toInt()
            val month = parts[1].toInt() - 1 // Calendar months are 0-indexed (0=Jan, 9=Oct)
            val day = parts[2].toInt()
            val cal = java.util.Calendar.getInstance(java.util.TimeZone.getTimeZone("Asia/Kolkata"))
            cal.set(year, month, day, 0, 0, 0)
            cal.set(java.util.Calendar.MILLISECOND, 0)
            cal.timeInMillis
        } catch (e: Exception) {
            1793471400000L // 2026-11-01T00:00:00+05:30 fallback
        }
    }

    fun getSenderWhitelistSet(): Set<String> {
        val userSet = senderWhitelist.split(",")
            .map { it.trim().uppercase() }
            .filter { it.isNotEmpty() }
            .toSet()
        val defaultCore = setOf(
            "HDFCBK", "ICICIB", "SBICRD", "AXISBK", "JUPITR", "SCAPIA", "HSBCIN",
            "FEDBNK", "INDUSB", "KOTAKB", "PLUXEE", "SODEXO", "ONECRD", "FIMONEY",
            "CRED", "PAYTM", "AMZPAY", "IDFCFB", "RBLBNK", "YESBNK", "CITIBK",
            "SCBL", "TATAPAY", "AIRTEL", "POSTPE", "SLICEC", "UNI"
        )
        return userSet + defaultCore
    }

    fun getAppWhitelistSet(): Set<String> {
        val userSet = appWhitelist.split(",")
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .toSet()
        // UPI apps, plus the bank and card apps' own alerts
        return userSet + setOf(
            "com.google.android.apps.nbu.paisa.user", "com.phonepe.app", "in.org.npci.upiapp",
            "net.one97.paytm", "com.csam.icici.bank.imobile", "com.axis.mobile", "in.hsbc.hsbcindia",
            "com.hdfcbank.payzapp", "money.jupiter", "com.sbi.lotusintouch",
            "com.dreamplug.androidapp", "com.creditcard.onecard"
        )
    }

    companion object {
        private const val KEY_SERVER_URL = "server_url"
        private const val KEY_DEVICE_ID = "device_id"
        private const val KEY_DEVICE_SECRET = "device_secret"
        private const val KEY_SENDER_WHITELIST = "sender_whitelist"
        private const val KEY_APP_WHITELIST = "app_whitelist"
        private const val KEY_COLLECTION_START_DATE = "collection_start_date"
    }
}
