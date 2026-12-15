package com.example.vietnamhistoryapp.data.model

data class YearDetailResponse(
    val year: Int,
    val id_giai_doan: Int?,
    val ten_giai_doan: String?,
    val can_zoom_to_months: Boolean,
    val zoom_state: String?,
    val total_events: Int,
    val months: List<MonthData>
)

data class MonthData(
    val thang: Int?,
    val label: String,
    val events: List<EventItem>
)

data class EventItem(
    val id: Int,
    val ten_sukien: String,
    val nam_dien_ra: Int?,
    val thang_dien_ra: Int?,
    val ngay_dien_ra: Int?,
    val noi_dung_tom_tat: String?,
    val thumbnail_url: String?
)
