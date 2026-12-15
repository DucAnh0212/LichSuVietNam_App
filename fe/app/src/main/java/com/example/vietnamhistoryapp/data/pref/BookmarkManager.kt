package com.example.vietnamhistoryapp.data.pref

import android.content.Context
import android.content.SharedPreferences
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken

data class BookmarkItem(
    val id: Int,
    val tenSukien: String,
    val namDienRa: Int? = null,
    val thumbnailUrl: String? = null,
    val idGiaiDoan: Int? = null,
    val tenGiaiDoan: String? = null
)

class BookmarkManager(context: Context) {

    private val prefs: SharedPreferences = context.getSharedPreferences("BOOKMARK_PREFS", Context.MODE_PRIVATE)
    private val gson = Gson()

    companion object {
        private const val KEY_BOOKMARKS = "KEY_BOOKMARKS_LIST"
    }

    fun getAllBookmarks(): List<BookmarkItem> {
        val json = prefs.getString(KEY_BOOKMARKS, null) ?: return emptyList()
        return try {
            val type = object : TypeToken<List<BookmarkItem>>() {}.type
            gson.fromJson(json, type) ?: emptyList()
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun isBookmarked(eventId: Int): Boolean {
        val bookmarks = getAllBookmarks()
        return bookmarks.any { it.id == eventId }
    }

    fun toggleBookmark(item: BookmarkItem): Boolean {
        val bookmarks = getAllBookmarks().toMutableList()
        val index = bookmarks.indexOfFirst { it.id == item.id }
        val nowBookmarked: Boolean
        if (index >= 0) {
            bookmarks.removeAt(index)
            nowBookmarked = false
        } else {
            bookmarks.add(0, item)
            nowBookmarked = true
        }
        val json = gson.toJson(bookmarks)
        prefs.edit().putString(KEY_BOOKMARKS, json).apply()
        return nowBookmarked
    }

    fun upsertBookmark(item: BookmarkItem) {
        val bookmarks = getAllBookmarks().toMutableList()
        val index = bookmarks.indexOfFirst { it.id == item.id }
        if (index >= 0) {
            bookmarks[index] = item
        } else {
            bookmarks.add(0, item)
        }
        val json = gson.toJson(bookmarks)
        prefs.edit().putString(KEY_BOOKMARKS, json).apply()
    }
}
