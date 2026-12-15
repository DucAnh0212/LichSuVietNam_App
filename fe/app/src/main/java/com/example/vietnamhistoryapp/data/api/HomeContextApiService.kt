package com.example.vietnamhistoryapp.data.api

import com.example.vietnamhistoryapp.data.model.EraContextResponse
import com.example.vietnamhistoryapp.data.model.HomeFeedResponse
import com.example.vietnamhistoryapp.data.model.StreamEventItem
import com.example.vietnamhistoryapp.data.model.TimelineSearchResponse
import retrofit2.http.GET
import retrofit2.http.Path
import retrofit2.http.Query

interface HomeContextApiService {

    @GET("api/v1/home/feed")
    suspend fun getHomeFeed(
        @Query("user_id") userId: String? = null
    ): HomeFeedResponse

    @GET("api/v1/eras/{era_id}/context")
    suspend fun getEraContext(
        @Path("era_id") eraId: Int
    ): EraContextResponse

    @GET("api/v1/timeline/search")
    suspend fun searchTimeline(
        @Query("q") query: String,
        @Query("backbone_events") backboneEvents: Boolean? = false
    ): TimelineSearchResponse

    @GET("api/v1/events/random")
    suspend fun getRandomEvent(): StreamEventItem
}
