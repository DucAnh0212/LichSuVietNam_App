package com.example.vietnamhistoryapp.data.model

import com.google.gson.annotations.SerializedName

data class OfflineEraDto(
    @SerializedName("id") val id: Int,
    @SerializedName("ten_giai_doan") val tenGiaiDoan: String? = null,
    @SerializedName("nam_bat_dau") val namBatDau: Int? = null,
    @SerializedName("nam_ket_thuc") val namKetThuc: Int? = null,
    @SerializedName("mo_ta") val moTa: String? = null
)

data class OfflineEventDto(
    @SerializedName("id") val id: Int,
    @SerializedName("id_giai_doan") val idGiaiDoan: Int? = null,
    @SerializedName("ten_sukien") val tenSukien: String? = null,
    @SerializedName("nam_dien_ra") val namDienRa: Int? = null,
    @SerializedName("thang_dien_ra") val thangDienRa: Int? = null,
    @SerializedName("ngay_dien_ra") val ngayDienRa: Int? = null,
    @SerializedName("noi_dung_tom_tat") val noiDungTomTat: String? = null,
    @SerializedName("noi_dung_chi_tiet") val noiDungChiTiet: String? = null,
    @SerializedName("thumbnail_url") val thumbnailUrl: String? = null
)

data class OfflineLinkDto(
    @SerializedName("id_sukien_goc") val idSukienGoc: Int,
    @SerializedName("id_sukien_lien_quan") val idSukienLienQuan: Int,
    @SerializedName("loai_lien_ket") val loaiLienKet: String? = null
)

data class OfflinePackResponse(
    @SerializedName("synced_at") val syncedAt: Long? = null,
    @SerializedName("total_eras") val totalEras: Int? = null,
    @SerializedName("total_events") val totalEvents: Int? = null,
    @SerializedName("total_cau_hoi_quiz") val totalCauHoiQuiz: Int? = null,
    @SerializedName("total_cau_hoi") val totalCauHoi: Int? = null,
    @SerializedName("eras") val eras: List<OfflineEraDto> = emptyList(),
    @SerializedName("events") val events: List<OfflineEventDto> = emptyList(),
    @SerializedName("links") val links: List<OfflineLinkDto> = emptyList(),
    @SerializedName("cau_hoi_quiz") val cauHoiQuiz: List<QuestionDto> = emptyList(),
    @SerializedName("cau_hoi_on_tap") val cauHoiOnTap: List<QuestionDto> = emptyList()
)
