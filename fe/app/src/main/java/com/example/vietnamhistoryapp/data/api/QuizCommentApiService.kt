package com.example.vietnamhistoryapp.data.api

import com.example.vietnamhistoryapp.data.model.CommentCreateRequest
import com.example.vietnamhistoryapp.data.model.CommentCreateResponse
import com.example.vietnamhistoryapp.data.model.CommentDeleteResponse
import com.example.vietnamhistoryapp.data.model.CommentReplyRequest
import com.example.vietnamhistoryapp.data.model.CommentUpdateRequest
import com.example.vietnamhistoryapp.data.model.EventCommentsResponse
import com.example.vietnamhistoryapp.data.model.EventQuizResponse
import com.example.vietnamhistoryapp.data.model.ForumOverviewResponse
import com.example.vietnamhistoryapp.data.model.NotificationReadResponse
import com.example.vietnamhistoryapp.data.model.NotificationsResponse
import com.example.vietnamhistoryapp.data.model.QuizProgressResponse
import com.example.vietnamhistoryapp.data.model.QuizProgressUpsertRequest
import com.example.vietnamhistoryapp.data.model.QuizResultCreateRequest
import com.example.vietnamhistoryapp.data.model.QuizResultCreateResponse
import com.example.vietnamhistoryapp.data.model.ReviewQuizResponse
import com.example.vietnamhistoryapp.data.model.UserQuizSummaryResponse
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

interface QuizCommentApiService {

    // 1. Lấy câu hỏi Quiz theo sự kiện
    @GET("api/v1/quiz/event/{event_id}")
    suspend fun getEventQuiz(
        @Path("event_id") eventId: Int
    ): EventQuizResponse

    // 2. Lấy tất cả câu hỏi ôn tập (hỗ trợ lọc era_id, event_id, exclude_ids)
    @GET("api/v1/cau-hoi-on-tap/all")
    suspend fun getAllReviewQuestions(
        @Query("era_id") eraId: Int? = null,
        @Query("event_id") eventId: Int? = null,
        @Query("exclude_ids") excludeIds: String? = null
    ): ReviewQuizResponse

    // 3. Lấy câu hỏi ôn tập ngẫu nhiên theo số lượng (hỗ trợ lọc era_id, event_id, exclude_ids)
    @GET("api/v1/cau-hoi-on-tap/random")
    suspend fun getRandomReviewQuestions(
        @Query("limit") limit: Int = 10,
        @Query("era_id") eraId: Int? = null,
        @Query("event_id") eventId: Int? = null,
        @Query("exclude_ids") excludeIds: String? = null
    ): ReviewQuizResponse

    // 4. Lưu kết quả Quiz
    @POST("api/v1/quiz/results")
    suspend fun saveQuizResult(
        @Body request: QuizResultCreateRequest
    ): QuizResultCreateResponse

    // 5. Thống kê lịch sử & tiến độ Quiz của User
    @GET("api/v1/quiz/results/{user_id}")
    suspend fun getUserQuizSummary(
        @Path("user_id") userId: String,
        @Query("event_id") eventId: Int? = null,
        @Query("limit") limit: Int = 20
    ): UserQuizSummaryResponse

    // 6. Lấy danh sách bình luận theo sự kiện
    @GET("api/v1/comments/event/{event_id}")
    suspend fun getEventComments(
        @Path("event_id") eventId: Int,
        @Query("page") page: Int = 1,
        @Query("limit") limit: Int = 20
    ): EventCommentsResponse

    // 7. Đăng bình luận mới
    @POST("api/v1/comments")
    suspend fun postComment(
        @Body request: CommentCreateRequest
    ): CommentCreateResponse

    // 8. Chỉnh sửa bình luận của chính mình
    @PUT("api/v1/comments/{comment_id}")
    suspend fun updateComment(
        @Path("comment_id") commentId: Long,
        @Body request: CommentUpdateRequest
    ): CommentCreateResponse

    // 9. Xóa bình luận
    @DELETE("api/v1/comments/{comment_id}")
    suspend fun deleteComment(
        @Path("comment_id") commentId: Long,
        @Query("user_id") userId: String
    ): CommentDeleteResponse

    // 10. Diễn đàn thảo luận tổng quan
    @GET("api/v1/comments/forum")
    suspend fun getForumOverview(
        @Query("page") page: Int? = 1,
        @Query("limit") limit: Int? = 20,
        @Query("hot_limit") hotLimit: Int? = 5
    ): ForumOverviewResponse

    // 11. Trả lời bình luận (Reply 2 cấp)
    @POST("api/v1/comments/{comment_id}/reply")
    suspend fun replyComment(
        @Path("comment_id") commentId: Long,
        @Body request: CommentReplyRequest
    ): CommentCreateResponse

    // 12. Lấy danh sách Thông báo của User
    @GET("api/v1/notifications/{user_id}")
    suspend fun getUserNotifications(
        @Path("user_id") userId: String,
        @Query("unread_only") unreadOnly: Boolean = false,
        @Query("page") page: Int = 1,
        @Query("limit") limit: Int = 20
    ): NotificationsResponse

    // 13. Đánh dấu 1 thông báo đã đọc
    @PATCH("api/v1/notifications/{notification_id}/read")
    suspend fun markNotificationRead(
        @Path("notification_id") notificationId: Long,
        @Query("user_id") userId: String
    ): NotificationReadResponse

    // 14. Đánh dấu tất cả thông báo đã đọc
    @PATCH("api/v1/notifications/{user_id}/read-all")
    suspend fun markAllNotificationsRead(
        @Path("user_id") userId: String
    ): NotificationReadResponse

    // 15. Lưu tiến độ làm dở Quiz
    @PUT("api/v1/quiz/progress")
    suspend fun saveQuizProgress(
        @Body request: QuizProgressUpsertRequest
    ): QuizProgressResponse

    // 16. Lấy tiến độ làm dở Quiz để khôi phục
    @GET("api/v1/quiz/progress/{user_id}")
    suspend fun getUserQuizProgress(
        @Path("user_id") userId: String,
        @Query("loai_quiz") loaiQuiz: String = "EVENT_QUIZ",
        @Query("event_id") eventId: Int? = null,
        @Query("include_questions") includeQuestions: Boolean = true
    ): QuizProgressResponse

    // 17. Xóa tiến độ làm dở Quiz khi đã nộp bài
    @DELETE("api/v1/quiz/progress")
    suspend fun deleteQuizProgress(
        @Query("user_id") userId: String,
        @Query("loai_quiz") loaiQuiz: String = "EVENT_QUIZ",
        @Query("event_id") eventId: Int? = null
    ): NotificationReadResponse
}
