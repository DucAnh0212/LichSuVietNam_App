package com.example.vietnamhistoryapp.data.pref

import android.content.Context
import android.content.SharedPreferences

class SessionManager(context: Context) {

    private val prefs: SharedPreferences = context.getSharedPreferences("USER_SESSION_PREFS", Context.MODE_PRIVATE)

    companion object {
        private const val KEY_USER_ID = "KEY_USER_ID"
        private const val KEY_USERNAME = "KEY_USERNAME"
        private const val KEY_EMAIL = "KEY_EMAIL"
        private const val KEY_HO_TEN = "KEY_HO_TEN"
        private const val KEY_ROLE = "KEY_ROLE"
        private const val KEY_ACCESS_TOKEN = "KEY_ACCESS_TOKEN"
        private const val KEY_REFRESH_TOKEN = "KEY_REFRESH_TOKEN"
    }

    fun saveUser(
        userId: String,
        username: String,
        email: String,
        hoTen: String?,
        role: String? = null,
        accessToken: String? = null,
        refreshToken: String? = null
    ) {
        val editor = prefs.edit()
            .putString(KEY_USER_ID, userId)
            .putString(KEY_USERNAME, username)
            .putString(KEY_EMAIL, email)
            .putString(KEY_HO_TEN, hoTen)
            .putString(KEY_ROLE, role)

        if (!accessToken.isNullOrEmpty()) {
            editor.putString(KEY_ACCESS_TOKEN, accessToken)
        }
        if (!refreshToken.isNullOrEmpty()) {
            editor.putString(KEY_REFRESH_TOKEN, refreshToken)
        }
        editor.apply()
    }

    fun saveTokens(accessToken: String, refreshToken: String? = null) {
        val editor = prefs.edit().putString(KEY_ACCESS_TOKEN, accessToken)
        if (!refreshToken.isNullOrEmpty()) {
            editor.putString(KEY_REFRESH_TOKEN, refreshToken)
        }
        editor.apply()
    }

    fun getAccessToken(): String? = prefs.getString(KEY_ACCESS_TOKEN, null)

    fun getRefreshToken(): String? = prefs.getString(KEY_REFRESH_TOKEN, null)

    fun getUserId(): String? = prefs.getString(KEY_USER_ID, null)

    fun getUsername(): String? = prefs.getString(KEY_USERNAME, null)

    fun getEmail(): String? = prefs.getString(KEY_EMAIL, null)

    fun getHoTen(): String? = prefs.getString(KEY_HO_TEN, null)

    fun getRole(): String? = prefs.getString(KEY_ROLE, null)

    fun isLoggedIn(): Boolean {
        val uid = getUserId()
        return !uid.isNullOrEmpty() && uid != "GUEST"
    }

    fun clearSession() {
        prefs.edit().clear().apply()
    }
}
