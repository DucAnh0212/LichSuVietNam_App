package com.example.vietnamhistoryapp.data.api

import com.example.vietnamhistoryapp.data.model.EventReadingProgressResponse
import com.example.vietnamhistoryapp.data.model.ReadingProgressRequest
import com.example.vietnamhistoryapp.data.model.ReadingProgressSaveResponse
import com.example.vietnamhistoryapp.data.model.UserReadingSummaryResponse
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

interface ReadingProgressApiService {

    // 1. Lưu hoặc cập nhật tiến trình đọc sự kiện
    @POST("api/v1/reading-progress")
    suspend fun saveReadingProgress(
        @Body request: ReadingProgressRequest
    ): ReadingProgressSaveResponse

    // 2. Lấy tiến trình đọc cụ thể của user đối với 1 sự kiện
    @GET("api/v1/reading-progress/{user_id}/{event_id}")
    suspend fun getEventReadingProgress(
        @Path("user_id") userId: String,
        @Path("event_id") eventId: Int
    ): EventReadingProgressResponse

    // 3. Lấy báo cáo tổng quan tiến trình đọc & lịch sử đọc gần đây
    @GET("api/v1/reading-progress/{user_id}/summary")
    suspend fun getUserReadingSummary(
        @Path("user_id") userId: String,
        @Query("limit") limit: Int = 10
    ): UserReadingSummaryResponse
}
