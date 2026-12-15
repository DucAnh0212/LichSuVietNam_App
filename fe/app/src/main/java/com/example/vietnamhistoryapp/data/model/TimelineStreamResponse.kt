package com.example.vietnamhistoryapp.data.model

data class TimelineStreamResponse(
    val items: List<StreamEventItem> = emptyList(),
    val has_more_down: Boolean? = false,
    val next_cursor: CursorData? = null
)

data class CursorData(
    val cursor_year: Int? = null,
    val cursor_id: Int? = null
)

data class StreamEventItem(
    val id: Int,
    val id_giai_doan: Int?,
    val ten_giai_doan: String?,
    val nam_dien_ra: Int?,
    val thang_dien_ra: Int? = null,
    val ngay_dien_ra: Int? = null,
    val ten_sukien: String?,
    val noi_dung_tom_tat: String?,
    val thumbnail_url: String? = null
)

data class EraUiModel(
    val eraId: Int,
    val eraName: String,
    val startYear: Int?,
    val endYear: Int?,
    val eventCount: Int,
    val description: String
)
