package com.example.vietnamhistoryapp.data.api

import android.content.Context
import com.example.vietnamhistoryapp.data.pref.SessionManager
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.concurrent.TimeUnit

object RetrofitClient {
    const val BASE_URL = "https://lichsuvietnam-app.onrender.com/"

    @Volatile
    private var sessionManager: SessionManager? = null

    fun init(context: Context) {
        if (sessionManager == null) {
            synchronized(this) {
                if (sessionManager == null) {
                    sessionManager = SessionManager(context.applicationContext)
                }
            }
        }
    }

    fun getSessionManager(): SessionManager? = sessionManager

    private val okHttpClient: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .addInterceptor { chain ->
                val sm = sessionManager
                val originalRequest = chain.request()

                if (originalRequest.header("Authorization") != null) {
                    chain.proceed(originalRequest)
                } else {
                    val token = sm?.getAccessToken()
                    if (!token.isNullOrEmpty()) {
                        val authenticatedRequest = originalRequest.newBuilder()
                            .header("Authorization", "Bearer $token")
                            .build()
                        chain.proceed(authenticatedRequest)
                    } else {
                        chain.proceed(originalRequest)
                    }
                }
            }
            .authenticator { route, response ->
                val sm = sessionManager ?: return@authenticator null
                TokenAuthenticator(sm, BASE_URL).authenticate(route, response)
            }
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .writeTimeout(20, TimeUnit.SECONDS)
            .build()
    }

    private val retrofit: Retrofit by lazy {
        Retrofit.Builder()
            .baseUrl(BASE_URL)
            .client(okHttpClient)
            .addConverterFactory(GsonConverterFactory.create())
            .build()
    }

    val instance: TimelineApiService by lazy {
        retrofit.create(TimelineApiService::class.java)
    }

    val authApi: AuthApiService by lazy {
        retrofit.create(AuthApiService::class.java)
    }

    val quizCommentApi: QuizCommentApiService by lazy {
        retrofit.create(QuizCommentApiService::class.java)
    }

    val readingProgressApi: ReadingProgressApiService by lazy {
        retrofit.create(ReadingProgressApiService::class.java)
    }

    val bookmarkApi: BookmarkApiService by lazy {
        retrofit.create(BookmarkApiService::class.java)
    }

    val homeContextApi: HomeContextApiService by lazy {
        retrofit.create(HomeContextApiService::class.java)
    }
}
