package com.example.vietnamhistoryapp.data.model

import com.google.gson.annotations.SerializedName

data class RegisterRequest(
    val username: String,
    val email: String,
    val password: String,
    val ho_ten: String? = null
)

data class RegisterResponse(
    val message: String,
    val user_id: String,
    val username: String,
    val ho_ten: String?,
    val role: String,
    val access_token: String? = null,
    val refresh_token: String? = null,
    val token_type: String? = "bearer",
    val expires_in: Int? = null
)

data class LoginRequest(
    val username: String,
    val password: String
)

data class LoginResponse(
    val message: String,
    val user_id: String,
    val username: String,
    val email: String,
    val ho_ten: String?,
    val role: String,
    val access_token: String? = null,
    val refresh_token: String? = null,
    val token_type: String? = "bearer",
    val expires_in: Int? = null
)

data class RefreshTokenRequest(
    @SerializedName("refresh_token") val refreshToken: String
)

data class RefreshTokenResponse(
    @SerializedName("access_token") val accessToken: String,
    @SerializedName("refresh_token") val refreshToken: String? = null,
    @SerializedName("token_type") val tokenType: String? = "bearer",
    @SerializedName("expires_in") val expiresIn: Int? = null
)

data class UserProfileResponse(
    @SerializedName("user_id") val userId: String,
    @SerializedName("username") val username: String,
    @SerializedName("email") val email: String,
    @SerializedName("ho_ten") val hoTen: String? = null,
    @SerializedName("role") val role: String? = "USER"
)

data class LogoutResponse(
    val message: String
)

data class SessionResponse(
    val valid: Boolean,
    val user_id: String,
    val username: String,
    val email: String,
    val ho_ten: String?,
    val role: String
)

data class ApiErrorResponse(
    val detail: String? = null,
    val message: String? = null
)
