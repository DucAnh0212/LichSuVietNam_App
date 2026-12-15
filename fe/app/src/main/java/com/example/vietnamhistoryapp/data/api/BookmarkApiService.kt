package com.example.vietnamhistoryapp.data.api

import com.example.vietnamhistoryapp.data.model.BookmarkListResponse
import com.example.vietnamhistoryapp.data.model.BookmarkStatusResponse
import com.example.vietnamhistoryapp.data.model.BookmarkToggleRequest
import com.example.vietnamhistoryapp.data.model.BookmarkToggleResponse
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

interface BookmarkApiService {

    @POST("api/v1/bookmarks/toggle")
    suspend fun toggleBookmark(
        @Body request: BookmarkToggleRequest
    ): BookmarkToggleResponse

    @GET("api/v1/bookmarks/{user_id}")
    suspend fun getUserBookmarks(
        @Path("user_id") userId: String,
        @Query("q") q: String? = null,
        @Query("era_id") eraId: Int? = null
    ): BookmarkListResponse

    @GET("api/v1/bookmarks/{user_id}/{event_id}")
    suspend fun getBookmarkStatus(
        @Path("user_id") userId: String,
        @Path("event_id") eventId: Int
    ): BookmarkStatusResponse

    @DELETE("api/v1/bookmarks/{user_id}/{event_id}")
    suspend fun deleteBookmark(
        @Path("user_id") userId: String,
        @Path("event_id") eventId: Int
    ): BookmarkStatusResponse
}
