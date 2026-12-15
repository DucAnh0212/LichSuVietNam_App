package com.example.vietnamhistoryapp.data.api

import com.example.vietnamhistoryapp.data.model.EventDetailResponse
import com.example.vietnamhistoryapp.data.model.OfflineEraDto
import com.example.vietnamhistoryapp.data.model.OfflinePackResponse
import com.example.vietnamhistoryapp.data.model.SearchEventItemDto
import com.example.vietnamhistoryapp.data.model.TimelineStreamResponse
import com.example.vietnamhistoryapp.data.model.YearDetailResponse
import retrofit2.http.GET
import retrofit2.http.Path
import retrofit2.http.Query

interface TimelineApiService {

    // 1. Tổng quan 24 thời kỳ lịch sử
    @GET("api/v1/timeline/overview")
    suspend fun getTimelineOverview(): List<OfflineEraDto>

    // 2. Dòng sự kiện phân trang Cursor
    @GET("api/v1/timeline/stream")
    suspend fun getTimelineStream(
        @Query("limit") limit: Int = 100,
        @Query("anchor_era_id") eraId: Int? = null,
        @Query("cursor_year") cursorYear: Int? = null,
        @Query("cursor_id") cursorId: Int? = null
    ): TimelineStreamResponse

    // 3. Chi tiết sự kiện gom nhóm theo tháng của 1 năm
    @GET("api/v1/timeline/year-detail/{year}")
    suspend fun getYearDetail(
        @Path("year") year: Int
    ): YearDetailResponse

    // 4. Chi tiết một sự kiện cụ thể
    @GET("api/v1/events/{event_id}")
    suspend fun getEventDetail(
        @Path("event_id") eventId: Int
    ): EventDetailResponse

    // 5. Tìm kiếm sự kiện (Backend Render trả về mảng JSON List<SearchEventItemDto> trực tiếp)
    @GET("api/v1/events/search")
    suspend fun searchEvents(
        @Query("q") query: String? = null,
        @Query("era_id") eraId: Int? = null,
        @Query("from_year") fromYear: Int? = null,
        @Query("to_year") toYear: Int? = null,
        @Query("limit") limit: Int = 20
    ): List<SearchEventItemDto>

    // 6. Gói dữ liệu đồng bộ Offline Pack
    @GET("api/v1/sync/offline-pack")
    suspend fun getOfflineSyncPack(
        @Query("since_year") sinceYear: Int? = null
    ): OfflinePackResponse
}
