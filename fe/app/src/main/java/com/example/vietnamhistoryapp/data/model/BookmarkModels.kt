package com.example.vietnamhistoryapp.data.model

import com.google.gson.annotations.SerializedName

data class BookmarkToggleRequest(
    @SerializedName("id_user") val idUser: String,
    @SerializedName("id_sukien") val idSukien: Int
)

data class BookmarkToggleResponse(
    @SerializedName("message") val message: String? = null,
    @SerializedName("is_bookmarked") val isBookmarked: Boolean
)

data class BookmarkStatusResponse(
    @SerializedName("id_user") val idUser: String? = null,
    @SerializedName("id_sukien") val idSukien: Int? = null,
    @SerializedName("is_bookmarked") val isBookmarked: Boolean
)

data class BookmarkItemDto(
    @SerializedName("id") val id: Int? = null,
    @SerializedName("id_user") val idUser: String? = null,
    @SerializedName("id_sukien") val idSukien: Int,
    @SerializedName("created_at") val createdAt: String? = null,
    @SerializedName("saved_at") val savedAt: String? = null,
    @SerializedName("is_bookmarked") val isBookmarked: Boolean = true,
    @SerializedName("id_giai_doan") val idGiaiDoan: Int? = null,
    @SerializedName("ten_giai_doan") val tenGiaiDoan: String? = null,
    @SerializedName("ten_sukien") val tenSukien: String? = null,
    @SerializedName("nam_dien_ra") val namDienRa: Int? = null,
    @SerializedName("noi_dung_tom_tat") val noiDungTomTat: String? = null,
    @SerializedName("thumbnail_url") val thumbnailUrl: String? = null
)

data class BookmarkListResponse(
    @SerializedName("user_id") val userId: String? = null,
    @SerializedName("page") val page: Int? = 1,
    @SerializedName("limit") val limit: Int? = 20,
    @SerializedName("total_bookmarks") val totalBookmarks: Int? = 0,
    @SerializedName("has_more") val hasMore: Boolean? = false,
    @SerializedName("bookmarked_event_ids") val bookmarkedEventIds: List<Int>? = emptyList(),
    @SerializedName("bookmarks") val bookmarks: List<BookmarkItemDto>? = emptyList()
)
