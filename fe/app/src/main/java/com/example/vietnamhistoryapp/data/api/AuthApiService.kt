package com.example.vietnamhistoryapp.data.api

import com.example.vietnamhistoryapp.data.model.LoginRequest
import com.example.vietnamhistoryapp.data.model.LoginResponse
import com.example.vietnamhistoryapp.data.model.LogoutResponse
import com.example.vietnamhistoryapp.data.model.RefreshTokenRequest
import com.example.vietnamhistoryapp.data.model.RefreshTokenResponse
import com.example.vietnamhistoryapp.data.model.RegisterRequest
import com.example.vietnamhistoryapp.data.model.RegisterResponse
import com.example.vietnamhistoryapp.data.model.SessionResponse
import com.example.vietnamhistoryapp.data.model.UserProfileResponse
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

interface AuthApiService {

    @POST("api/v1/auth/register")
    suspend fun register(@Body request: RegisterRequest): RegisterResponse

    @POST("api/v1/auth/login")
    suspend fun login(@Body request: LoginRequest): LoginResponse

    @POST("api/v1/auth/refresh")
    suspend fun refreshToken(@Body request: RefreshTokenRequest): RefreshTokenResponse

    @POST("api/v1/auth/logout")
    suspend fun logout(): LogoutResponse

    @GET("api/v1/auth/me")
    suspend fun getProfile(): UserProfileResponse

    @GET("api/v1/auth/session/{user_id}")
    suspend fun checkSession(@Path("user_id") userId: String): SessionResponse
}
