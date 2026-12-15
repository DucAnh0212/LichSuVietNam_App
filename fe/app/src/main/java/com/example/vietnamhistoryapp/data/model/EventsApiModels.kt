package com.example.vietnamhistoryapp.data.model

import com.google.gson.annotations.SerializedName

data class SearchEventResponseDto(
    @SerializedName("value") val value: List<SearchEventItemDto>? = emptyList(),
    @SerializedName("Count") val count: Int? = 0
)

data class SearchEventItemDto(
    val id: Int,
    val id_giai_doan: Int?,
    val ten_giai_doan: String?,
    val ten_sukien: String?,
    val nam_dien_ra: Int?,
    val thang_dien_ra: Int?,
    val ngay_dien_ra: Int?,
    val noi_dung_tom_tat: String?,
    val thumbnail_url: String?
)

data class EventDetailResponse(
    val id: Int,
    val ten_sukien: String?,
    val thumbnail_url: String? = null,
    val giai_doan: EraSimpleInfoDto?,
    val nam_dien_ra: Int?,
    val thang_dien_ra: Int?,
    val ngay_dien_ra: Int?,
    val noi_dung_tom_tat: String?,
    val noi_dung_chi_tiet: String?,
    val noi_dung_chi_tiet_linked: String?,
    val media: List<EventMediaDto>? = emptyList(),
    val lien_ket_su_kien: CausalLinksDto? = null
)

data class EraSimpleInfoDto(
    val id: Int?,
    val ten_giai_doan: String?
)

data class EventMediaDto(
    val id: Int,
    val loai_media: String?,
    val url_link: String?,
    val tieu_de: String?,
    val is_thumbnail: Boolean? = false,
    val nguon_goc: String? = null
)

data class CausalLinksDto(
    @SerializedName("TIEN_DE") val tienDe: List<RelatedEventNodeDto>? = emptyList(),
    @SerializedName("KET_QUA") val ketQua: List<RelatedEventNodeDto>? = emptyList()
)

data class RelatedEventNodeDto(
    val id: Int,
    val ten_sukien: String?,
    val nam_dien_ra: Int?
)
