package com.example.vietnamhistoryapp.data.model

import com.google.gson.annotations.SerializedName

// ==========================================
// A. CÂU HỎI QUIZ & ÔN TẬP
// ==========================================

data class QuestionDto(
    @SerializedName("id") val id: Int,
    @SerializedName("id_sukien") val idSukien: Int? = null,
    @SerializedName("cau_hoi") val cauHoi: String,
    @SerializedName("dap_an_a") val dapAnA: String,
    @SerializedName("dap_an_b") val dapAnB: String,
    @SerializedName("dap_an_c") val dapAnC: String,
    @SerializedName("dap_an_d") val dapAnD: String,
    @SerializedName("dap_an_dung") val dapAnDung: String, // "A" | "B" | "C" | "D"
    @SerializedName("giai_thich") val giaiThich: String? = null
)

data class QuizUserStatusDto(
    @SerializedName("user_id") val userId: String? = null,
    @SerializedName("attempts_count") val attemptsCount: Int? = 0,
    @SerializedName("best_percentage") val bestPercentage: Double? = 0.0,
    @SerializedName("is_passed") val isPassed: Boolean? = false,
    @SerializedName("last_completed_at") val lastCompletedAt: String? = null
)

data class EventQuizResponse(
    @SerializedName("event_id") val eventId: Int,
    @SerializedName("total_questions") val totalQuestions: Int,
    @SerializedName("questions") val questions: List<QuestionDto> = emptyList(),
    @SerializedName("user_status") val userStatus: QuizUserStatusDto? = null
)

data class ReviewQuizResponse(
    @SerializedName("total_questions") val totalQuestions: Int,
    @SerializedName("questions") val questions: List<QuestionDto> = emptyList()
)

// ==========================================
// B. LƯU & THỐNG KÊ KẾT QUẢ QUIZ (TIẾN ĐỘ)
// ==========================================

data class QuizResultCreateRequest(
    @SerializedName("id_user") val idUser: String,
    @SerializedName("id_sukien") val idSukien: Int? = null,
    @SerializedName("loai_quiz") val loaiQuiz: String, // "EVENT_QUIZ" | "ON_TAP"
    @SerializedName("diem_so") val diemSo: Int,
    @SerializedName("tong_so_cau") val tongSoCau: Int,
    @SerializedName("danh_gia") val danhGia: String? = null
)

data class QuizResultDto(
    @SerializedName("id") val id: Long,
    @SerializedName("id_user") val idUser: String,
    @SerializedName("id_sukien") val idSukien: Int? = null,
    @SerializedName("loai_quiz") val loaiQuiz: String,
    @SerializedName("diem_so") val diemSo: Int,
    @SerializedName("tong_so_cau") val tongSoCau: Int,
    @SerializedName("phan_tram_dung") val phanTramDung: Double,
    @SerializedName("danh_gia") val danhGia: String? = null,
    @SerializedName("completed_at") val completedAt: String? = null
)

data class QuizResultCreateResponse(
    @SerializedName("message") val message: String,
    @SerializedName("result") val result: QuizResultDto? = null
)

data class UserQuizSummaryResponse(
    @SerializedName("user_id") val userId: String,
    @SerializedName("total_attempts") val totalAttempts: Int,
    @SerializedName("passed_attempts") val passedAttempts: Int,
    @SerializedName("average_percentage") val averagePercentage: Double,
    @SerializedName("best_percentage") val bestPercentage: Double,
    @SerializedName("completed_event_ids") val completedEventIds: List<Int> = emptyList(),
    @SerializedName("history") val history: List<QuizResultDto> = emptyList()
)

// ==========================================
// C. BÌNH LUẬN DIỄN ĐÀN
// ==========================================

data class CommentDto(
    @SerializedName("id") val id: Long,
    @SerializedName("id_sukien") val idSukien: Int,
    @SerializedName("id_user") val idUser: String,
    @SerializedName("parent_id") val parentId: Long? = null,
    @SerializedName("reply_to_user_id") val replyToUserId: String? = null,
    @SerializedName("reply_to_name") val replyToName: String? = null,
    @SerializedName("ten_hien_thi") val tenHienThi: String? = null,
    @SerializedName("noi_dung") val noiDung: String,
    @SerializedName("is_owner") val isOwner: Boolean = false,
    @SerializedName("created_at") val createdAt: String? = null,
    @SerializedName("updated_at") val updatedAt: String? = null,
    @SerializedName("thoi_gian_hien_thi") val thoiGianHienThi: String? = null,
    @SerializedName("reply_count") val replyCount: Int = 0,
    @SerializedName("replies") val replies: List<CommentDto>? = emptyList()
)

data class EventCommentsResponse(
    @SerializedName("event_id") val eventId: Int,
    @SerializedName("page") val page: Int,
    @SerializedName("limit") val limit: Int,
    @SerializedName("total_comments") val totalComments: Int,
    @SerializedName("has_more") val hasMore: Boolean = false,
    @SerializedName("comments") val comments: List<CommentDto> = emptyList()
)

data class CommentCreateRequest(
    @SerializedName("id_sukien") val idSukien: Int,
    @SerializedName("id_user") val idUser: String,
    @SerializedName("parent_id") val parentId: Long? = null,
    @SerializedName("ten_hien_thi") val tenHienThi: String? = null,
    @SerializedName("noi_dung") val noiDung: String
)

data class CommentReplyRequest(
    @SerializedName("id_user") val idUser: String,
    @SerializedName("ten_hien_thi") val tenHienThi: String? = null,
    @SerializedName("noi_dung") val noiDung: String
)

data class CommentUpdateRequest(
    @SerializedName("id_user") val idUser: String,
    @SerializedName("noi_dung") val noiDung: String
)

data class CommentCreateResponse(
    @SerializedName("message") val message: String,
    @SerializedName("comment") val comment: CommentDto? = null
)

data class CommentDeleteResponse(
    @SerializedName("message") val message: String,
    @SerializedName("deleted_id") val deletedId: Long? = null
)

data class ForumHotEventDto(
    @SerializedName("id_sukien") val idSukien: Int? = null,
    @SerializedName("ten_sukien") val tenSukien: String? = null,
    @SerializedName("comments_count") val commentsCount: Int? = 0
)

data class ForumOverviewResponse(
    @SerializedName("page") val page: Int? = 1,
    @SerializedName("limit") val limit: Int? = 20,
    @SerializedName("total_comments") val totalComments: Int? = 0,
    @SerializedName("has_more") val hasMore: Boolean? = false,
    @SerializedName("hot_events") val hotEvents: List<ForumHotEventDto>? = emptyList(),
    @SerializedName("comments") val comments: List<CommentDto>? = emptyList()
)

// ==========================================
// D. THÔNG BÁO (NOTIFICATIONS)
// ==========================================

data class NotificationTargetDto(
    @SerializedName("event_id") val eventId: Int? = null,
    @SerializedName("parent_comment_id") val parentCommentId: Long? = null,
    @SerializedName("comment_id") val commentId: Long? = null
)

data class NotificationItemDto(
    @SerializedName("id") val id: Long,
    @SerializedName("display_text") val displayText: String,
    @SerializedName("is_read") val isRead: Boolean = false,
    @SerializedName("created_at") val createdAt: String? = null,
    @SerializedName("thoi_gian_hien_thi") val thoiGianHienThi: String? = null,
    @SerializedName("target") val target: NotificationTargetDto? = null
)

data class NotificationsResponse(
    @SerializedName("user_id") val userId: String? = null,
    @SerializedName("unread_count") val unreadCount: Int = 0,
    @SerializedName("total_notifications") val totalNotifications: Int = 0,
    @SerializedName("has_more") val hasMore: Boolean = false,
    @SerializedName("notifications") val notifications: List<NotificationItemDto> = emptyList()
)

data class NotificationReadResponse(
    @SerializedName("message") val message: String? = null,
    @SerializedName("updated_count") val updatedCount: Int? = null
)

// ==========================================
// E. LƯU & KHÔI PHỤC TIẾN ĐỘ QUIZ (QUIZ PROGRESS)
// ==========================================

data class QuizProgressUpsertRequest(
    @SerializedName("id_user") val idUser: String,
    @SerializedName("loai_quiz") val loaiQuiz: String = "EVENT_QUIZ",
    @SerializedName("id_sukien") val idSukien: Int? = null,
    @SerializedName("era_id") val eraId: Int? = null,
    @SerializedName("scope_key") val scopeKey: String? = null,
    @SerializedName("current_index") val currentIndex: Int = 0,
    @SerializedName("tong_so_cau") val tongSoCau: Int = 0,
    @SerializedName("question_ids") val questionIds: List<Int> = emptyList(),
    @SerializedName("answers") val answers: Map<String, String> = emptyMap()
)

data class QuizProgressResponse(
    @SerializedName("user_id") val userId: String? = null,
    @SerializedName("has_progress") val hasProgress: Boolean = false,
    @SerializedName("loai_quiz") val loaiQuiz: String? = null,
    @SerializedName("id_sukien") val idSukien: Int? = null,
    @SerializedName("current_index") val currentIndex: Int = 0,
    @SerializedName("tong_so_cau") val tongSoCau: Int = 0,
    @SerializedName("answered_count") val answeredCount: Int = 0,
    @SerializedName("question_ids") val questionIds: List<Int> = emptyList(),
    @SerializedName("answers") val answers: Map<String, String> = emptyMap(),
    @SerializedName("questions") val questions: List<QuestionDto> = emptyList()
)
