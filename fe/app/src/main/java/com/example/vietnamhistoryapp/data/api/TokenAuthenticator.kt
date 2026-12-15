package com.example.vietnamhistoryapp.data.api

import android.util.Log
import com.example.vietnamhistoryapp.data.model.RefreshTokenRequest
import com.example.vietnamhistoryapp.data.model.RefreshTokenResponse
import com.example.vietnamhistoryapp.data.pref.SessionManager
import com.google.gson.Gson
import okhttp3.Authenticator
import okhttp3.MediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.Response
import okhttp3.Route

class TokenAuthenticator(
    private val sessionManager: SessionManager,
    private val baseUrl: String
) : Authenticator {

    private val gson = Gson()

    override fun authenticate(route: Route?, response: Response): Request? {
        val requestPath = response.request().url().encodedPath()
        if (requestPath.contains("/auth/login") || requestPath.contains("/auth/refresh")) {
            return null
        }

        val currentAccessToken = sessionManager.getAccessToken()
        val requestToken = response.request().header("Authorization")?.replace("Bearer ", "")
        if (!currentAccessToken.isNullOrEmpty() && currentAccessToken != requestToken) {
            return response.request().newBuilder()
                .header("Authorization", "Bearer $currentAccessToken")
                .build()
        }

        val refreshToken = sessionManager.getRefreshToken()
        if (refreshToken.isNullOrEmpty()) {
            sessionManager.clearSession()
            return null
        }

        synchronized(this) {
            val updatedAccessToken = sessionManager.getAccessToken()
            if (!updatedAccessToken.isNullOrEmpty() && updatedAccessToken != requestToken) {
                return response.request().newBuilder()
                    .header("Authorization", "Bearer $updatedAccessToken")
                    .build()
            }

            return try {
                val refreshClient = OkHttpClient()
                val jsonBody = gson.toJson(RefreshTokenRequest(refreshToken))
                val mediaType = MediaType.parse("application/json; charset=utf-8")
                val requestBody = RequestBody.create(mediaType, jsonBody)
                val refreshUrl = if (baseUrl.endsWith("/")) "${baseUrl}api/v1/auth/refresh" else "$baseUrl/api/v1/auth/refresh"

                val refreshRequest = Request.Builder()
                    .url(refreshUrl)
                    .post(requestBody)
                    .build()

                val refreshResponse = refreshClient.newCall(refreshRequest).execute()
                if (refreshResponse.isSuccessful) {
                    val responseBody = refreshResponse.body()?.string()
                    val refreshData = gson.fromJson(responseBody, RefreshTokenResponse::class.java)

                    if (refreshData != null && !refreshData.accessToken.isNullOrEmpty()) {
                        sessionManager.saveTokens(refreshData.accessToken, refreshData.refreshToken)
                        Log.d("TokenAuthenticator", "Successfully refreshed access token")
                        response.request().newBuilder()
                            .header("Authorization", "Bearer ${refreshData.accessToken}")
                            .build()
                    } else {
                        sessionManager.clearSession()
                        null
                    }
                } else {
                    Log.w("TokenAuthenticator", "Refresh token failed with code ${refreshResponse.code()}")
                    sessionManager.clearSession()
                    null
                }
            } catch (e: Exception) {
                Log.e("TokenAuthenticator", "Error refreshing token", e)
                sessionManager.clearSession()
                null
            }
        }
    }
}
