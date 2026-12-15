package com.example.vietnamhistoryapp.ui

import android.content.Intent
import android.os.Bundle
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.core.widget.NestedScrollView
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.model.CommentDto
import com.example.vietnamhistoryapp.data.model.ForumHotEventDto
import com.example.vietnamhistoryapp.data.model.NotificationItemDto
import com.example.vietnamhistoryapp.data.pref.SessionManager
import androidx.fragment.app.DialogFragment
import com.google.android.material.card.MaterialCardView
import kotlinx.coroutines.launch

class ForumBottomSheetDialog : DialogFragment() {

    private lateinit var progressBarForum: ProgressBar
    private lateinit var tvForumError: TextView
    private lateinit var scrollViewForum: NestedScrollView
    private lateinit var layoutNotificationsSection: LinearLayout
    private lateinit var tvHeaderNotifications: TextView
    private lateinit var btnMarkAllRead: TextView
    private lateinit var containerNotifications: LinearLayout
    private var chipNotifAll: TextView? = null
    private var chipNotifUnread: TextView? = null
    private var filterUnreadOnly = false
    private var cachedNotifications: List<NotificationItemDto> = emptyList()
    private var cachedUnreadCount: Int = 0
    private lateinit var tvHeaderHotEvents: TextView
    private lateinit var rvHotEvents: RecyclerView
    private lateinit var rvForumComments: RecyclerView

    var onNotificationsUpdated: (() -> Unit)? = null

    override fun onDismiss(dialog: android.content.DialogInterface) {
        super.onDismiss(dialog)
        onNotificationsUpdated?.invoke()
    }

    override fun onStart() {
        super.onStart()
        dialog?.window?.let { win ->
            val dm = resources.displayMetrics
            val popupWidth = (dm.widthPixels * 0.90f).toInt().coerceAtMost((380 * dm.density).toInt())
            win.setLayout(popupWidth, ViewGroup.LayoutParams.WRAP_CONTENT)
            win.setBackgroundDrawableResource(android.R.color.transparent)
            win.setGravity(android.view.Gravity.TOP or android.view.Gravity.END)
            val params = win.attributes
            params.x = (12 * dm.density).toInt()
            params.y = (62 * dm.density).toInt()
            params.dimAmount = 0.35f
            win.attributes = params
        }
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        return inflater.inflate(R.layout.dialog_forum_overview, container, false)
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        // Mở bung nhẹ từ góc trên phải (vị trí nút Chuông) kiểu Facebook
        view.alpha = 0f
        view.scaleX = 0.92f
        view.scaleY = 0.92f
        view.post {
            view.pivotX = view.width.toFloat()
            view.pivotY = 0f
            view.animate()
                .alpha(1f)
                .scaleX(1f)
                .scaleY(1f)
                .setDuration(180L)
                .setInterpolator(android.view.animation.DecelerateInterpolator())
                .start()
        }

        progressBarForum = view.findViewById(R.id.progressBarForum)
        tvForumError = view.findViewById(R.id.tvForumError)
        scrollViewForum = view.findViewById(R.id.scrollViewForum)
        layoutNotificationsSection = view.findViewById(R.id.layoutNotificationsSection)
        tvHeaderNotifications = view.findViewById(R.id.tvHeaderNotifications)
        btnMarkAllRead = view.findViewById(R.id.btnMarkAllRead)
        containerNotifications = view.findViewById(R.id.containerNotifications)
        chipNotifAll = view.findViewById(R.id.chipNotifAll)
        chipNotifUnread = view.findViewById(R.id.chipNotifUnread)
        tvHeaderHotEvents = view.findViewById(R.id.tvHeaderHotEvents)
        rvHotEvents = view.findViewById(R.id.rvHotEvents)
        rvForumComments = view.findViewById(R.id.rvForumComments)

        rvHotEvents.layoutManager = LinearLayoutManager(requireContext(), LinearLayoutManager.HORIZONTAL, false)
        rvForumComments.layoutManager = LinearLayoutManager(requireContext())

        setupNotificationFilterChips()
        loadUserNotifications()
    }

    private fun setupNotificationFilterChips() {
        chipNotifAll?.setOnClickListener {
            filterUnreadOnly = false
            updateFilterChipStyles()
            val uid = SessionManager(requireContext()).getUserId() ?: return@setOnClickListener
            renderFacebookNotificationList(uid)
        }
        chipNotifUnread?.setOnClickListener {
            filterUnreadOnly = true
            updateFilterChipStyles()
            val uid = SessionManager(requireContext()).getUserId() ?: return@setOnClickListener
            renderFacebookNotificationList(uid)
        }
        updateFilterChipStyles()
    }

    private fun updateFilterChipStyles() {
        val ctx = context ?: return
        val activeColor = android.graphics.Color.parseColor("#1A120B")
        val inactiveColor = ContextCompat.getColor(ctx, R.color.app_text_primary)
        if (!filterUnreadOnly) {
            chipNotifAll?.setBackgroundResource(R.drawable.bg_badge_gold)
            chipNotifAll?.setTextColor(activeColor)
            chipNotifUnread?.setBackgroundResource(R.drawable.bg_search_bar)
            chipNotifUnread?.setTextColor(inactiveColor)
        } else {
            chipNotifUnread?.setBackgroundResource(R.drawable.bg_badge_gold)
            chipNotifUnread?.setTextColor(activeColor)
            chipNotifAll?.setBackgroundResource(R.drawable.bg_search_bar)
            chipNotifAll?.setTextColor(inactiveColor)
        }
    }

    private fun loadUserNotifications() {
        val userId = SessionManager(requireContext()).getUserId()?.takeIf { it.isNotBlank() && it != "GUEST" }
        if (userId == null) {
            progressBarForum.visibility = View.GONE
            scrollViewForum.visibility = View.GONE
            tvForumError.text = "Hãy đăng nhập để nhận thông báo khi có người trả lời bình luận của bạn."
            tvForumError.visibility = View.VISIBLE
            return
        }

        progressBarForum.visibility = View.VISIBLE
        tvForumError.visibility = View.GONE
        scrollViewForum.visibility = View.GONE

        btnMarkAllRead.setOnClickListener { anchor ->
            val popup = android.widget.PopupMenu(requireContext(), anchor)
            popup.menu.add(0, 1, 0, "Đánh dấu tất cả là đã đọc")
            popup.setOnMenuItemClickListener {
                lifecycleScope.launch {
                    try {
                        RetrofitClient.quizCommentApi.markAllNotificationsRead(userId)
                        Toast.makeText(requireContext(), "Đã đánh dấu đã đọc tất cả thông báo", Toast.LENGTH_SHORT).show()
                        onNotificationsUpdated?.invoke()
                        loadUserNotifications()
                    } catch (e: Exception) {
                        Log.w("ForumBottomSheet", "Error marking all notifications read", e)
                    }
                }
                true
            }
            popup.show()
        }

        lifecycleScope.launch {
            try {
                val resp = RetrofitClient.quizCommentApi.getUserNotifications(userId = userId, page = 1, limit = 30)
                if (!isAdded) return@launch
                progressBarForum.visibility = View.GONE

                cachedNotifications = resp.notifications
                cachedUnreadCount = resp.unreadCount

                if (cachedNotifications.isEmpty()) {
                    scrollViewForum.visibility = View.GONE
                    tvForumError.text = "Bạn chưa có thông báo nào."
                    tvForumError.visibility = View.VISIBLE
                    return@launch
                }

                scrollViewForum.visibility = View.VISIBLE
                layoutNotificationsSection.visibility = View.VISIBLE
                chipNotifUnread?.text = if (cachedUnreadCount > 0) "Chưa đọc ($cachedUnreadCount)" else "Chưa đọc"
                btnMarkAllRead.visibility = if (cachedUnreadCount > 0) View.VISIBLE else View.GONE

                renderFacebookNotificationList(userId)
            } catch (e: Exception) {
                Log.w("ForumBottomSheet", "Could not load user notifications", e)
                if (!isAdded) return@launch
                progressBarForum.visibility = View.GONE
                scrollViewForum.visibility = View.GONE
                tvForumError.text = "Không thể tải thông báo lúc này. Vui lòng thử lại sau!"
                tvForumError.visibility = View.VISIBLE
            }
        }
    }

    private fun renderFacebookNotificationList(userId: String) {
        val visibleItems = if (filterUnreadOnly) {
            cachedNotifications.filter { !it.isRead }
        } else {
            cachedNotifications
        }

        tvHeaderNotifications.text = when {
            filterUnreadOnly && visibleItems.isEmpty() -> "KHÔNG CÓ THÔNG BÁO CHƯA ĐỌC"
            filterUnreadOnly -> "CHƯA ĐỌC (${visibleItems.size})"
            cachedUnreadCount > 0 -> "MỚI (${cachedUnreadCount}) • TẤT CẢ (${visibleItems.size})"
            else -> "TRƯỚC ĐÓ (${visibleItems.size})"
        }

        renderNotificationItems(userId, visibleItems)
    }

    private fun renderNotificationItems(userId: String, items: List<NotificationItemDto>) {
        containerNotifications.removeAllViews()
        val ctx = requireContext()
        val inflater = LayoutInflater.from(ctx)
        val density = resources.displayMetrics.density
        val dbHelper = com.example.vietnamhistoryapp.data.local.OfflineDatabaseHelper(ctx)

        val accentColor = ContextCompat.getColor(ctx, R.color.app_accent)
        val secondaryColor = ContextCompat.getColor(ctx, R.color.app_text_secondary)
        val cardColor = ContextCompat.getColor(ctx, R.color.app_card)

        for (notif in items) {
            val row = inflater.inflate(R.layout.item_notification_fb, containerNotifications, false)
            val tvMessage = row.findViewById<TextView>(R.id.tvNotifMessage)
            val tvEventTitle = row.findViewById<TextView>(R.id.tvNotifEventTitle)
            val tvTime = row.findViewById<TextView>(R.id.tvNotifTime)
            val viewUnreadDot = row.findViewById<View>(R.id.viewUnreadDot)

            // Nền highlight dịu kiểu Facebook cho thông báo chưa đọc
            val rowBg = android.graphics.drawable.GradientDrawable().apply {
                cornerRadius = 12f * density
                if (!notif.isRead) {
                    val tint = androidx.core.graphics.ColorUtils.setAlphaComponent(accentColor, 34)
                    setColor(androidx.core.graphics.ColorUtils.compositeColors(tint, cardColor))
                } else {
                    setColor(android.graphics.Color.TRANSPARENT)
                }
            }
            row.background = rowBg

            // Format nội dung kiểu Facebook: "**Tên** đã trả lời bình luận của bạn: "Nội dung""
            val dashIdx = notif.displayText.indexOf('-')
            if (dashIdx > 0 && dashIdx < notif.displayText.length - 1) {
                val sender = notif.displayText.substring(0, dashIdx).trim()
                val body = notif.displayText.substring(dashIdx + 1).trim()
                val fullText = "$sender đã trả lời bình luận của bạn: \"$body\""
                val ssb = android.text.SpannableStringBuilder(fullText)
                ssb.setSpan(
                    android.text.style.StyleSpan(android.graphics.Typeface.BOLD),
                    0,
                    sender.length,
                    android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE
                )
                tvMessage.text = ssb
            } else {
                tvMessage.text = notif.displayText
            }

            // Tên bài đọc thật (tự cắt ... 1 dòng) + icon dia_chi.png
            val targetEventId = notif.target?.eventId
            val eventTitle = targetEventId?.let { eid ->
                dbHelper.getOfflineEventDetail(eid)?.ten_sukien ?: "Sự kiện #$eid"
            }
            if (!eventTitle.isNullOrBlank()) {
                tvEventTitle.text = eventTitle
                tvEventTitle.visibility = View.VISIBLE
            } else {
                tvEventTitle.visibility = View.GONE
            }

            // Thời gian tương đối (nổi màu nếu chưa đọc giống FB)
            if (!notif.thoiGianHienThi.isNullOrBlank()) {
                tvTime.text = notif.thoiGianHienThi
                tvTime.setTextColor(if (!notif.isRead) accentColor else secondaryColor)
                tvTime.setTypeface(null, if (!notif.isRead) android.graphics.Typeface.BOLD else android.graphics.Typeface.NORMAL)
                tvTime.visibility = View.VISIBLE
            } else {
                tvTime.visibility = View.GONE
            }

            // Chấm tròn chưa đọc bên phải giống Facebook
            viewUnreadDot.visibility = if (!notif.isRead) View.VISIBLE else View.GONE

            row.setOnClickListener {
                lifecycleScope.launch {
                    if (!notif.isRead) {
                        try {
                            RetrofitClient.quizCommentApi.markNotificationRead(notif.id, userId)
                            onNotificationsUpdated?.invoke()
                        } catch (_: Exception) {}
                    }
                    if (targetEventId != null) {
                        openEventDetail(targetEventId, openComments = true)
                    }
                }
            }

            containerNotifications.addView(row)
        }
    }

    private fun loadForumOverview() {
        progressBarForum.visibility = View.VISIBLE
        tvForumError.visibility = View.GONE
        scrollViewForum.visibility = View.GONE

        lifecycleScope.launch {
            try {
                val response = RetrofitClient.quizCommentApi.getForumOverview(page = 1, limit = 20, hotLimit = 5)
                progressBarForum.visibility = View.GONE
                scrollViewForum.visibility = View.VISIBLE

                val hotEvents = response.hotEvents.orEmpty()
                if (hotEvents.isNotEmpty()) {
                    tvHeaderHotEvents.visibility = View.VISIBLE
                    rvHotEvents.visibility = View.VISIBLE
                    rvHotEvents.adapter = ForumHotEventsAdapter(hotEvents) { event ->
                        event.idSukien?.let { openEventDetail(it) }
                    }
                } else {
                    tvHeaderHotEvents.visibility = View.GONE
                    rvHotEvents.visibility = View.GONE
                }

                val comments = response.comments.orEmpty()
                rvForumComments.adapter = ForumCommentsAdapter(comments) { comment ->
                    openEventDetail(comment.idSukien)
                }

            } catch (e: Exception) {
                Log.e("ForumBottomSheet", "Error loading forum overview", e)
                progressBarForum.visibility = View.GONE
                tvForumError.visibility = View.VISIBLE
            }
        }
    }

    private fun openEventDetail(eventId: Int, openComments: Boolean = false) {
        dismiss()
        val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
            putExtra("EXTRA_EVENT_ID", eventId)
            putExtra("EXTRA_OPEN_COMMENTS_TAB", openComments)
        }
        startActivity(intent)
    }

    // Adapter cho Hot Events
    private class ForumHotEventsAdapter(
        private val items: List<ForumHotEventDto>,
        private val onItemClick: (ForumHotEventDto) -> Unit
    ) : RecyclerView.Adapter<ForumHotEventsAdapter.ViewHolder>() {

        class ViewHolder(view: View) : RecyclerView.ViewHolder(view) {
            val tvTitle: TextView = view.findViewById(R.id.tvHotEventTitle)
            val tvComments: TextView = view.findViewById(R.id.tvHotEventComments)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
            val view = LayoutInflater.from(parent.context).inflate(R.layout.item_forum_hot_event, parent, false)
            return ViewHolder(view)
        }

        override fun onBindViewHolder(holder: ViewHolder, position: Int) {
            val item = items[position]
            holder.tvTitle.text = item.tenSukien ?: "Sự kiện #${item.idSukien ?: 0}"
            holder.tvComments.text = "💬 ${item.commentsCount ?: 0} bình luận"
            holder.itemView.setOnClickListener { onItemClick(item) }
        }

        override fun getItemCount(): Int = items.size
    }

    // Adapter cho Forum Comments
    private class ForumCommentsAdapter(
        private val items: List<CommentDto>,
        private val onItemClick: (CommentDto) -> Unit
    ) : RecyclerView.Adapter<ForumCommentsAdapter.ViewHolder>() {

        class ViewHolder(view: View) : RecyclerView.ViewHolder(view) {
            val tvUser: TextView = view.findViewById(R.id.tvForumUser)
            val tvEvent: TextView = view.findViewById(R.id.tvForumEvent)
            val tvContent: TextView = view.findViewById(R.id.tvForumContent)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
            val view = LayoutInflater.from(parent.context).inflate(R.layout.item_forum_comment, parent, false)
            return ViewHolder(view)
        }

        override fun onBindViewHolder(holder: ViewHolder, position: Int) {
            val item = items[position]
            holder.tvUser.text = item.tenHienThi ?: item.idUser.take(8)
            holder.tvEvent.text = "📍 Tại sự kiện #${item.idSukien}"
            holder.tvContent.text = item.noiDung
            holder.itemView.setOnClickListener { onItemClick(item) }
        }

        override fun getItemCount(): Int = items.size
    }
}
