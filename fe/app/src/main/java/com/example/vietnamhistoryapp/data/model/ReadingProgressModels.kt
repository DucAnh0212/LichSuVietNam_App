package com.example.vietnamhistoryapp.data.model

import com.google.gson.annotations.SerializedName

data class ReadingProgressRequest(
    @SerializedName("id_user") val idUser: String,
    @SerializedName("id_sukien") val idSukien: Int,
    @SerializedName("toa_do_scroll") val toaDoScroll: Int,
    @SerializedName("phan_tram_hoan_thanh") val phanTramHoanThanh: Double,
    @SerializedName("da_hoan_thanh") val daHoanThanh: Boolean
)

data class ReadingProgressSaveResponse(
    @SerializedName("message") val message: String,
    @SerializedName("id_user") val idUser: String,
    @SerializedName("id_sukien") val idSukien: Int,
    @SerializedName("da_hoan_thanh") val daHoanThanh: Boolean
)

data class EventReadingProgressResponse(
    @SerializedName("id_sukien") val idSukien: Int,
    @SerializedName("toa_do_scroll") val toaDoScroll: Int,
    @SerializedName("phan_tram_hoan_thanh") val phanTramHoanThanh: Double,
    @SerializedName("da_hoan_thanh") val daHoanThanh: Boolean,
    @SerializedName("quiz_unlocked") val quizUnlocked: Boolean = false,
    @SerializedName("last_read_at") val lastReadAt: String? = null
)

data class RecentReadingItemDto(
    @SerializedName("id_sukien") val idSukien: Int,
    @SerializedName("ten_sukien") val tenSukien: String,
    @SerializedName("nam_dien_ra") val namDienRa: Int? = null,
    @SerializedName("ten_giai_doan") val tenGiaiDoan: String? = null,
    @SerializedName("toa_do_scroll") val toaDoScroll: Int,
    @SerializedName("phan_tram_hoan_thanh") val phanTramHoanThanh: Double,
    @SerializedName("da_hoan_thanh") val daHoanThanh: Boolean,
    @SerializedName("quiz_unlocked") val quizUnlocked: Boolean = false,
    @SerializedName("last_read_at") val lastReadAt: String? = null,
    @SerializedName("thumbnail_url") val thumbnailUrl: String? = null
)

data class UserReadingSummaryResponse(
    @SerializedName("user_id") val userId: String,
    @SerializedName("total_system_events") val totalSystemEvents: Int,
    @SerializedName("completed_events") val completedEvents: Int,
    @SerializedName("in_progress_events") val inProgressEvents: Int,
    @SerializedName("completion_percentage") val completionPercentage: Double,
    @SerializedName("last_active_event") val lastActiveEvent: RecentReadingItemDto? = null,
    @SerializedName("recent_history") val recentHistory: List<RecentReadingItemDto> = emptyList()
)
