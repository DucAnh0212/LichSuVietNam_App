package com.example.vietnamhistoryapp.data.model

import com.google.gson.annotations.SerializedName

data class HomeFeedDateDto(
    @SerializedName("day") val day: Int? = null,
    @SerializedName("month") val month: Int? = null,
    @SerializedName("label") val label: String? = null
)

data class HomeFeedStatsDto(
    @SerializedName("read_events_count") val readEventsCount: Int? = 0,
    @SerializedName("in_progress_events_count") val inProgressEventsCount: Int? = 0,
    @SerializedName("total_events_count") val totalEventsCount: Int? = 0,
    @SerializedName("completed_eras_count") val completedErasCount: Int? = 0,
    @SerializedName("explored_eras_count") val exploredErasCount: Int? = 0,
    @SerializedName("total_eras_count") val totalErasCount: Int? = 0,
    @SerializedName("bookmarks_count") val bookmarksCount: Int? = 0,
    @SerializedName("quiz_attempts_count") val quizAttemptsCount: Int? = 0,
    @SerializedName("avg_quiz_score") val avgQuizScore: Double? = 0.0
)

data class HomeFeedEraDto(
    @SerializedName("id") val id: Int? = null,
    @SerializedName("ten_giai_doan") val tenGiaiDoan: String? = null,
    @SerializedName("nam_bat_dau") val namBatDau: Int? = null,
    @SerializedName("nam_ket_thuc") val namKetThuc: Int? = null,
    @SerializedName("so_su_kien") val soSuKien: Int? = 0
)

data class HomeFeedResponse(
    @SerializedName("date") val date: HomeFeedDateDto? = null,
    @SerializedName("stats") val stats: HomeFeedStatsDto? = null,
    @SerializedName("on_this_day") val onThisDay: StreamEventItem? = null,
    @SerializedName("mini_quiz") val miniQuiz: QuestionDto? = null,
    @SerializedName("continue_reading") val continueReading: List<RecentReadingItemDto>? = emptyList(),
    @SerializedName("ready_for_quiz") val readyForQuiz: List<StreamEventItem>? = emptyList(),
    @SerializedName("featured_events") val featuredEvents: List<StreamEventItem>? = emptyList(),
    @SerializedName("eras") val eras: List<HomeFeedEraDto>? = emptyList()
)

data class EraBackboneEventsDto(
    @SerializedName("opening") val opening: StreamEventItem? = null,
    @SerializedName("highlight") val highlight: StreamEventItem? = null,
    @SerializedName("closing") val closing: StreamEventItem? = null
)

data class EraContextCurrentDto(
    @SerializedName("id") val id: Int? = null,
    @SerializedName("ten_giai_doan") val tenGiaiDoan: String? = null,
    @SerializedName("nam_bat_dau") val namBatDau: Int? = null,
    @SerializedName("nam_ket_thuc") val namKetThuc: Int? = null,
    @SerializedName("so_su_kien") val soSuKien: Int? = 0,
    @SerializedName("backbone_events") val backboneEvents: EraBackboneEventsDto? = null
)

data class EraContextPreviousDto(
    @SerializedName("id") val id: Int? = null,
    @SerializedName("ten_giai_doan") val tenGiaiDoan: String? = null,
    @SerializedName("transition_events") val transitionEvents: List<StreamEventItem>? = emptyList()
)

data class EraContextNextDto(
    @SerializedName("id") val id: Int? = null,
    @SerializedName("ten_giai_doan") val tenGiaiDoan: String? = null,
    @SerializedName("opening_events") val openingEvents: List<StreamEventItem>? = emptyList()
)

data class EraContextResponse(
    @SerializedName("current_era") val currentEra: EraContextCurrentDto? = null,
    @SerializedName("previous_era") val previousEra: EraContextPreviousDto? = null,
    @SerializedName("next_era") val nextEra: EraContextNextDto? = null
)

data class TimelineSearchResponse(
    @SerializedName("matched_eras") val matchedEras: List<EraSimpleInfoDto>? = emptyList(),
    @SerializedName("events") val events: List<StreamEventItem>? = emptyList()
)
