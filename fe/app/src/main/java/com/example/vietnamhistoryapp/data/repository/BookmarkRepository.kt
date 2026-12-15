package com.example.vietnamhistoryapp.data.repository

import android.content.Context
import android.util.Log
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.local.OfflineDatabaseHelper
import com.example.vietnamhistoryapp.data.model.BookmarkToggleRequest
import com.example.vietnamhistoryapp.data.pref.BookmarkItem
import com.example.vietnamhistoryapp.data.pref.BookmarkManager
import com.example.vietnamhistoryapp.data.pref.SessionManager

class BookmarkRepository(context: Context) {

    private val appContext = context.applicationContext
    private val sessionManager = SessionManager(context)
    private val bookmarkManager = BookmarkManager(context)

    suspend fun toggleBookmark(
        eventId: Int,
        title: String,
        year: Int?,
        thumbnailUrl: String?,
        eraId: Int? = null,
        eraName: String? = null
    ): Boolean {
        val userId = sessionManager.getUserId()
        val localItem = BookmarkItem(
            id = eventId,
            tenSukien = title,
            namDienRa = year,
            thumbnailUrl = thumbnailUrl,
            idGiaiDoan = eraId,
            tenGiaiDoan = eraName
        )

        // 1. Toggle local cache immediately for instant UI feedback
        val localState = bookmarkManager.toggleBookmark(localItem)

        // 2. Sync with backend API if user is logged in
        if (!userId.isNullOrEmpty() && userId != "GUEST") {
            try {
                val request = BookmarkToggleRequest(idUser = userId, idSukien = eventId)
                val response = RetrofitClient.bookmarkApi.toggleBookmark(request)
                
                // Align local state if server returned explicit is_bookmarked status
                if (response.isBookmarked != localState) {
                    bookmarkManager.toggleBookmark(localItem)
                }
                return response.isBookmarked
            } catch (e: Exception) {
                Log.w("BookmarkRepository", "Error syncing bookmark toggle with server, using local state $localState", e)
            }
        }
        return localState
    }

    suspend fun isBookmarked(eventId: Int): Boolean {
        val userId = sessionManager.getUserId()
        val localState = bookmarkManager.isBookmarked(eventId)

        if (!userId.isNullOrEmpty() && userId != "GUEST") {
            try {
                val response = RetrofitClient.bookmarkApi.getBookmarkStatus(userId, eventId)
                return response.isBookmarked
            } catch (e: Exception) {
                Log.w("BookmarkRepository", "Error checking online bookmark status, fallback to local $localState", e)
            }
        }
        return localState
    }

    suspend fun getBookmarks(query: String? = null): List<BookmarkItem> {
        val userId = sessionManager.getUserId()
        val localList = bookmarkManager.getAllBookmarks()
        val cleanQuery = query?.trim()?.takeIf { it.isNotEmpty() }

        if (!userId.isNullOrEmpty() && userId != "GUEST") {
            try {
                val response = RetrofitClient.bookmarkApi.getUserBookmarks(
                    userId = userId,
                    q = cleanQuery
                )
                val onlineItems = response.bookmarks.orEmpty()
                val mappedList = onlineItems.map { dto ->
                    BookmarkItem(
                        id = dto.idSukien,
                        tenSukien = dto.tenSukien ?: "Sự kiện lịch sử",
                        namDienRa = dto.namDienRa,
                        thumbnailUrl = dto.thumbnailUrl,
                        idGiaiDoan = dto.idGiaiDoan,
                        tenGiaiDoan = dto.tenGiaiDoan
                    )
                }

                // Sync server items to local BookmarkManager only for unfiltered full list
                if (cleanQuery == null) {
                    for (item in mappedList) {
                        bookmarkManager.upsertBookmark(item)
                    }
                    return if (mappedList.isNotEmpty()) mappedList else enrichLocalBookmarks(localList)
                }
                return mappedList
            } catch (e: Exception) {
                Log.w("BookmarkRepository", "Error fetching online bookmarks, fallback to local list (${localList.size} items)", e)
            }
        }
        return filterLocalBookmarks(enrichLocalBookmarks(localList), cleanQuery)
    }

    private fun enrichLocalBookmarks(items: List<BookmarkItem>): List<BookmarkItem> {
        val needsEnrich = items.any { it.namDienRa == null || it.tenGiaiDoan.isNullOrBlank() }
        if (!needsEnrich) return items
        return try {
            val dbHelper = OfflineDatabaseHelper(appContext)
            items.map { item ->
                if (item.namDienRa != null && !item.tenGiaiDoan.isNullOrBlank()) {
                    item
                } else {
                    val detail = dbHelper.getOfflineEventDetail(item.id)
                    if (detail != null) {
                        item.copy(
                            namDienRa = item.namDienRa ?: detail.nam_dien_ra,
                            idGiaiDoan = item.idGiaiDoan ?: detail.giai_doan?.id,
                            tenGiaiDoan = item.tenGiaiDoan?.takeIf { it.isNotBlank() } ?: detail.giai_doan?.ten_giai_doan
                        )
                    } else {
                        item
                    }
                }
            }
        } catch (_: Exception) {
            items
        }
    }

    private fun filterLocalBookmarks(items: List<BookmarkItem>, cleanQuery: String?): List<BookmarkItem> {
        if (cleanQuery == null) return items
        val qLower = cleanQuery.lowercase()
        val yearQuery = cleanQuery.toIntOrNull()
        return items.filter { item ->
            item.tenSukien.lowercase().contains(qLower) ||
                (item.tenGiaiDoan?.lowercase()?.contains(qLower) == true) ||
                (yearQuery != null && item.namDienRa == yearQuery) ||
                (item.namDienRa?.toString()?.contains(qLower) == true)
        }
    }
}
