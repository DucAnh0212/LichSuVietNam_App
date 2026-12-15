package com.example.vietnamhistoryapp.ui

import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.os.Bundle
import android.util.Log
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.bumptech.glide.Glide
import com.bumptech.glide.load.engine.DiskCacheStrategy
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.local.OfflineDatabaseHelper
import com.example.vietnamhistoryapp.data.model.QuestionDto
import com.example.vietnamhistoryapp.data.model.RecentReadingItemDto
import com.example.vietnamhistoryapp.data.pref.SessionManager
import com.example.vietnamhistoryapp.data.pref.ThemeManager
import com.example.vietnamhistoryapp.utils.DateFormatterUtils
import com.example.vietnamhistoryapp.utils.MotionUtils.applyPressBounce
import com.example.vietnamhistoryapp.utils.MotionUtils.playPopEffect
import com.google.android.material.bottomnavigation.BottomNavigationView
import com.google.android.material.card.MaterialCardView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Calendar

class HomeFragment : Fragment() {

    private lateinit var ivAvatar: ImageView
    private lateinit var tvGreeting: TextView
    private lateinit var btnToggleTheme: ImageView
    private lateinit var ivSearchIcon: ImageView
    private lateinit var ivBellIcon: ImageView
    private var tvBellBadge: TextView? = null
    private var badgePollingJob: kotlinx.coroutines.Job? = null

    // Stats Ribbon
    private lateinit var tvStatArticles: TextView
    private lateinit var tvStatEras: TextView
    private lateinit var tvStatQuiz: TextView

    // Today Banner
    private lateinit var cardTodayBanner: MaterialCardView
    private lateinit var ivBannerThumbnail: ImageView
    private lateinit var tvBannerDate: TextView
    private lateinit var tvBannerTitle: TextView
    private lateinit var tvBannerEventName: TextView
    private lateinit var tvBannerSummary: TextView
    private lateinit var btnExploreBanner: Button

    // Random Discovery CTA
    private lateinit var btnCatRandomTravel: MaterialCardView

    // Mini Quiz
    private lateinit var cardMiniQuiz: MaterialCardView
    private lateinit var btnRefreshMiniQuiz: TextView
    private lateinit var tvMiniQuestionText: TextView
    private lateinit var btnMiniOptA: Button
    private lateinit var btnMiniOptB: Button
    private lateinit var btnMiniOptC: Button
    private lateinit var btnMiniOptD: Button
    private lateinit var layoutMiniExplanation: LinearLayout
    private lateinit var tvMiniExplanationResult: TextView
    private lateinit var tvMiniExplanationText: TextView

    private var currentMiniQuestion: QuestionDto? = null
    private var miniAnswered = false

    // Continue Reading
    private lateinit var layoutContinueReadingHeader: View
    private lateinit var hsvContinueReading: View
    private lateinit var tvContinueReadingHeader: TextView
    private lateinit var containerContinueReading: LinearLayout

    // Các Bài Nên Đọc
    private lateinit var containerRecommendedEvents: LinearLayout

    private lateinit var sessionManager: SessionManager

    override fun onCreateView(
        inflater: LayoutInflater, container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        return inflater.inflate(R.layout.fragment_home, container, false)
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        sessionManager = SessionManager(requireContext())

        initViews(view)
        setupNavigationListeners()
        setupMiniQuizListeners()
    }

    override fun onResume() {
        super.onResume()
        updateGreeting()
        updateThemeToggleButton()
        loadUnreadNotificationBadge()
        startBadgePolling()
        loadHomeFeedData()
    }

    override fun onPause() {
        super.onPause()
        badgePollingJob?.cancel()
    }

    override fun onHiddenChanged(hidden: Boolean) {
        super.onHiddenChanged(hidden)
        if (!hidden && isAdded) {
            loadUnreadNotificationBadge()
            startBadgePolling()
        } else {
            badgePollingJob?.cancel()
        }
    }

    private fun startBadgePolling() {
        badgePollingJob?.cancel()
        val userId = sessionManager.getUserId()?.takeIf { it.isNotBlank() && it != "GUEST" } ?: return
        badgePollingJob = viewLifecycleOwner.lifecycleScope.launch {
            while (true) {
                kotlinx.coroutines.delay(15000L)
                if (isAdded && !isHidden) {
                    loadUnreadNotificationBadge()
                }
            }
        }
    }

    private fun loadUnreadNotificationBadge() {
        val userId = sessionManager.getUserId()?.takeIf { it.isNotBlank() && it != "GUEST" }
        if (userId == null) {
            tvBellBadge?.visibility = View.GONE
            return
        }
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val resp = RetrofitClient.quizCommentApi.getUserNotifications(userId = userId, unreadOnly = true, page = 1, limit = 1)
                if (!isAdded) return@launch
                if (resp.unreadCount > 0) {
                    tvBellBadge?.text = if (resp.unreadCount > 9) "9+" else resp.unreadCount.toString()
                    tvBellBadge?.visibility = View.VISIBLE
                } else {
                    tvBellBadge?.visibility = View.GONE
                }
            } catch (_: Exception) {
                tvBellBadge?.visibility = View.GONE
            }
        }
    }

    private fun initViews(view: View) {
        ivAvatar = view.findViewById(R.id.ivAvatar)
        tvGreeting = view.findViewById(R.id.tvGreeting)
        btnToggleTheme = view.findViewById(R.id.btnToggleTheme)
        ivSearchIcon = view.findViewById(R.id.ivSearchIcon)
        ivBellIcon = view.findViewById(R.id.ivBellIcon)
        tvBellBadge = view.findViewById(R.id.tvBellBadge)

        tvStatArticles = view.findViewById(R.id.tvStatArticles)
        tvStatEras = view.findViewById(R.id.tvStatEras)
        tvStatQuiz = view.findViewById(R.id.tvStatQuiz)

        cardTodayBanner = view.findViewById(R.id.cardTodayBanner)
        ivBannerThumbnail = view.findViewById(R.id.ivBannerThumbnail)
        tvBannerDate = view.findViewById(R.id.tvBannerDate)
        tvBannerTitle = view.findViewById(R.id.tvBannerTitle)
        tvBannerEventName = view.findViewById(R.id.tvBannerEventName)
        tvBannerSummary = view.findViewById(R.id.tvBannerSummary)
        btnExploreBanner = view.findViewById(R.id.btnExploreBanner)

        btnCatRandomTravel = view.findViewById(R.id.btnCatRandomTravel)

        cardMiniQuiz = view.findViewById(R.id.cardMiniQuiz)
        btnRefreshMiniQuiz = view.findViewById(R.id.btnRefreshMiniQuiz)
        tvMiniQuestionText = view.findViewById(R.id.tvMiniQuestionText)
        btnMiniOptA = view.findViewById(R.id.btnMiniOptA)
        btnMiniOptB = view.findViewById(R.id.btnMiniOptB)
        btnMiniOptC = view.findViewById(R.id.btnMiniOptC)
        btnMiniOptD = view.findViewById(R.id.btnMiniOptD)
        layoutMiniExplanation = view.findViewById(R.id.layoutMiniExplanation)
        tvMiniExplanationResult = view.findViewById(R.id.tvMiniExplanationResult)
        tvMiniExplanationText = view.findViewById(R.id.tvMiniExplanationText)

        layoutContinueReadingHeader = view.findViewById(R.id.layoutContinueReadingHeader)
        hsvContinueReading = view.findViewById(R.id.hsvContinueReading)
        tvContinueReadingHeader = view.findViewById(R.id.tvContinueReadingHeader)
        containerContinueReading = view.findViewById(R.id.containerContinueReading)

        containerRecommendedEvents = view.findViewById(R.id.containerRecommendedEvents)
    }

    private fun setupNavigationListeners() {
        val bottomNav = requireActivity().findViewById<BottomNavigationView>(R.id.bottom_nav)

        btnToggleTheme.setOnClickListener {
            val newDark = !ThemeManager.isDarkMode(requireContext())
            ThemeManager.setDarkMode(requireContext(), newDark)
            updateThemeToggleButton()
        }

        ivBellIcon.setOnClickListener {
            val dialog = ForumBottomSheetDialog()
            dialog.onNotificationsUpdated = {
                if (isAdded) loadUnreadNotificationBadge()
            }
            dialog.show(parentFragmentManager, "ForumBottomSheetDialog")
        }

        ivAvatar.setOnClickListener {
            bottomNav?.selectedItemId = R.id.nav_profile
        }

        ivSearchIcon.setOnClickListener {
            bottomNav?.selectedItemId = R.id.nav_discovery
        }

        btnCatRandomTravel.applyPressBounce()
        cardTodayBanner.applyPressBounce(0.98f)
        btnExploreBanner.applyPressBounce()

        btnCatRandomTravel.setOnClickListener {
            performRandomTravel()
        }
    }

    private fun updateGreeting() {
        val hoTen = sessionManager.getHoTen()
        val username = sessionManager.getUsername()
        val displayName = hoTen ?: username ?: "người lạ"
        tvGreeting.text = "Xin chào, $displayName!"
    }

    private fun updateThemeToggleButton() {
        val isDark = ThemeManager.isDarkMode(requireContext())
        btnToggleTheme.setImageResource(if (isDark) R.drawable.sang else R.drawable.toi)
    }

    private fun loadHomeFeedData() {
        val todayCal = Calendar.getInstance()
        tvBannerDate.text = "${todayCal.get(Calendar.DAY_OF_MONTH)} tháng ${todayCal.get(Calendar.MONTH) + 1}"
        tvBannerEventName.text = "Đang tìm dấu ấn lịch sử hôm nay..."
        tvBannerSummary.text = "Đang đồng bộ sự kiện nổi bật theo dòng thời gian..."
        btnExploreBanner.visibility = View.INVISIBLE

        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val currentUserId = sessionManager.getUserId()?.takeIf { it != "GUEST" }
                val feed = RetrofitClient.homeContextApi.getHomeFeed(userId = currentUserId)
                if (!isAdded) return@launch

                // 1. Stats Ribbon
                val stats = feed.stats
                if (stats != null) {
                    tvStatArticles.text = "${stats.readEventsCount ?: 0} Bài đã đọc"
                    tvStatEras.text = "${stats.exploredErasCount ?: 0}/${stats.totalErasCount ?: 24} Thời kỳ"
                    tvStatQuiz.text = "${stats.quizAttemptsCount ?: 0} Lượt Quiz"
                } else {
                    loadStatsRibbonOffline()
                }

                // 2. Banner "Ngày này năm xưa"
                val event = feed.onThisDay
                if (event != null) {
                    val dateDto = feed.date
                    if (dateDto?.day != null && dateDto.month != null) {
                        tvBannerDate.text = "${dateDto.day} tháng ${dateDto.month}"
                    }
                    val yearStr = DateFormatterUtils.formatYear(event.nam_dien_ra ?: 0)
                    tvBannerEventName.text = "${event.ten_sukien ?: "Sự kiện lịch sử"} ($yearStr)"
                    tvBannerSummary.text = event.noi_dung_tom_tat ?: "Cùng khám phá diễn biến và bối cảnh lịch sử của sự kiện này."

                    val thumb = event.thumbnail_url
                    if (!thumb.isNullOrBlank()) {
                        Glide.with(this@HomeFragment)
                            .load(thumb)
                            .centerCrop()
                            .diskCacheStrategy(DiskCacheStrategy.ALL)
                            .placeholder(R.drawable.ic_temple)
                            .into(ivBannerThumbnail)
                    }

                    val openEvent = View.OnClickListener {
                        val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                            putExtra("EXTRA_EVENT_ID", event.id)
                        }
                        startActivity(intent)
                    }
                    cardTodayBanner.setOnClickListener(openEvent)
                    btnExploreBanner.text = "KHÁM PHÁ NGAY ➔"
                    btnExploreBanner.visibility = View.VISIBLE
                    btnExploreBanner.setOnClickListener(openEvent)
                } else {
                    loadTodayEventBannerOffline()
                }

                // 3. Mini Quiz
                val miniQ = feed.miniQuiz
                if (miniQ != null) {
                    displayMiniQuestion(miniQ)
                } else {
                    loadMiniQuizQuestion()
                }

                // 4. Continue Reading
                val recentHistory = feed.continueReading.orEmpty()
                if (recentHistory.isNotEmpty()) {
                    layoutContinueReadingHeader.visibility = View.VISIBLE
                    hsvContinueReading.visibility = View.VISIBLE
                    tvContinueReadingHeader.text = "TIẾP TỤC ĐỌC"
                    containerContinueReading.removeAllViews()
                    for (item in recentHistory) {
                        containerContinueReading.addView(createContinueReadingCard(item))
                    }
                } else {
                    layoutContinueReadingHeader.visibility = View.GONE
                    hsvContinueReading.visibility = View.GONE
                    containerContinueReading.removeAllViews()
                }

                // 5. Các Bài Nên Đọc (thay thế Khám phá 24 thời kỳ)
                val featured = feed.featuredEvents.orEmpty()
                if (featured.isNotEmpty()) {
                    containerRecommendedEvents.removeAllViews()
                    for (item in featured.take(5)) {
                        containerRecommendedEvents.addView(createRecommendedEventCard(item.id, item.ten_sukien ?: "Sự kiện", item.thumbnail_url))
                    }
                } else {
                    loadRecommendedFirstEventsOffline()
                }

            } catch (e: Exception) {
                Log.w("HomeFragment", "Online home feed failed, using offline fallback", e)
                loadOfflineHomeFeed()
            }
        }
    }

    private fun loadOfflineHomeFeed() {
        loadStatsRibbonOffline()
        loadTodayEventBannerOffline()
        loadMiniQuizQuestion()
        layoutContinueReadingHeader.visibility = View.GONE
        hsvContinueReading.visibility = View.GONE
        loadRecommendedFirstEventsOffline()
    }

    private fun loadStatsRibbonOffline() {
        val userId = sessionManager.getUserId()
        lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(requireContext())
            val completedSet = dbHelper.getCompletedEventIds()
            val articlesCount = completedSet.size

            var quizAttempts = 0
            if (!userId.isNullOrEmpty() && userId != "GUEST") {
                try {
                    val summary = RetrofitClient.quizCommentApi.getUserQuizSummary(userId)
                    quizAttempts = summary.totalAttempts
                } catch (e: Exception) {
                    Log.w("HomeFragment", "Failed fetching quiz summary online", e)
                }
            }

            withContext(Dispatchers.Main) {
                if (!isAdded) return@withContext
                tvStatArticles.text = "$articlesCount Bài đã đọc"
                tvStatEras.text = "24 Thời kỳ"
                tvStatQuiz.text = "$quizAttempts Lượt Quiz"
            }
        }
    }

    private fun loadTodayEventBannerOffline() {
        val cal = Calendar.getInstance()
        val month = cal.get(Calendar.MONTH) + 1
        val day = cal.get(Calendar.DAY_OF_MONTH)

        tvBannerDate.text = "$day tháng $month"

        viewLifecycleOwner.lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(requireContext())
            val allItems = dbHelper.getAllOfflineStreamItems()

            val event = allItems.firstOrNull { it.thang_dien_ra == month && it.ngay_dien_ra == day }
                ?: allItems.firstOrNull { it.thang_dien_ra == month }
                ?: allItems.firstOrNull { it.id == 1 }
                ?: allItems.firstOrNull()

            withContext(Dispatchers.Main) {
                if (!isAdded) return@withContext

                if (event != null) {
                    val yearStr = DateFormatterUtils.formatYear(event.nam_dien_ra ?: 0)
                    tvBannerEventName.text = "${event.ten_sukien ?: "Sự kiện lịch sử"} ($yearStr)"
                    tvBannerSummary.text = event.noi_dung_tom_tat ?: "Cùng khám phá diễn biến và bối cảnh lịch sử của sự kiện này."

                    if (!event.thumbnail_url.isNullOrBlank()) {
                        Glide.with(this@HomeFragment)
                            .load(event.thumbnail_url)
                            .centerCrop()
                            .diskCacheStrategy(DiskCacheStrategy.ALL)
                            .placeholder(R.drawable.ic_temple)
                            .into(ivBannerThumbnail)
                    }

                    val openEvent = View.OnClickListener {
                        val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                            putExtra("EXTRA_EVENT_ID", event.id)
                        }
                        startActivity(intent)
                    }

                    cardTodayBanner.setOnClickListener(openEvent)
                    btnExploreBanner.text = "KHÁM PHÁ NGAY ➔"
                    btnExploreBanner.visibility = View.VISIBLE
                    btnExploreBanner.setOnClickListener(openEvent)
                } else {
                    tvBannerEventName.text = "Khám phá lịch sử Việt Nam"
                    tvBannerSummary.text = "Hàng ngàn năm dựng nước và giữ nước vĩ đại..."
                    val goDiscovery = View.OnClickListener {
                        activity?.findViewById<com.google.android.material.bottomnavigation.BottomNavigationView>(R.id.bottom_nav)?.selectedItemId = R.id.nav_discovery
                    }
                    cardTodayBanner.setOnClickListener(goDiscovery)
                    btnExploreBanner.text = "KHÁM PHÁ DÒNG THỜI GIAN ➔"
                    btnExploreBanner.visibility = View.VISIBLE
                    btnExploreBanner.setOnClickListener(goDiscovery)
                }
            }
        }
    }

    private fun setupMiniQuizListeners() {
        btnRefreshMiniQuiz.applyPressBounce(0.95f)
        btnRefreshMiniQuiz.setOnClickListener {
            btnRefreshMiniQuiz.playPopEffect(1.12f)
            loadMiniQuizQuestion()
        }

        btnMiniOptA.applyPressBounce(0.97f)
        btnMiniOptB.applyPressBounce(0.97f)
        btnMiniOptC.applyPressBounce(0.97f)
        btnMiniOptD.applyPressBounce(0.97f)
        btnMiniOptA.setOnClickListener { checkMiniAnswer("A") }
        btnMiniOptB.setOnClickListener { checkMiniAnswer("B") }
        btnMiniOptC.setOnClickListener { checkMiniAnswer("C") }
        btnMiniOptD.setOnClickListener { checkMiniAnswer("D") }
    }

    private fun loadMiniQuizQuestion() {
        miniAnswered = false
        resetMiniOptionStyles()
        layoutMiniExplanation.visibility = View.GONE
        tvMiniQuestionText.text = "Đang tải câu hỏi..."

        viewLifecycleOwner.lifecycleScope.launch(Dispatchers.IO) {
            var question: QuestionDto? = null
            try {
                val response = RetrofitClient.quizCommentApi.getRandomReviewQuestions(limit = 1)
                question = response.questions.firstOrNull()
            } catch (e: Exception) {
                Log.w("HomeFragment", "Online mini quiz API failed, attempting offline SQLite fallback", e)
            }

            if (question == null && isAdded) {
                try {
                    val dbHelper = OfflineDatabaseHelper(requireContext())
                    val questions = dbHelper.getOfflineReviewQuestions(randomLimit = 1)
                    question = questions.firstOrNull()
                } catch (e: Exception) {
                    Log.w("HomeFragment", "Offline mini quiz SQLite failed", e)
                }
            }

            withContext(Dispatchers.Main) {
                if (!isAdded) return@withContext
                if (question != null) {
                    displayMiniQuestion(question)
                } else {
                    tvMiniQuestionText.text = "Không thể tải câu hỏi lúc này."
                }
            }
        }
    }

    private fun displayMiniQuestion(q: QuestionDto) {
        currentMiniQuestion = q
        tvMiniQuestionText.text = q.cauHoi
        btnMiniOptA.text = "A. ${q.dapAnA}"
        btnMiniOptB.text = "B. ${q.dapAnB}"
        btnMiniOptC.text = "C. ${q.dapAnC}"
        btnMiniOptD.text = "D. ${q.dapAnD}"

        val viewsToAnimate = listOf(tvMiniQuestionText, btnMiniOptA, btnMiniOptB, btnMiniOptC, btnMiniOptD)
        viewsToAnimate.forEachIndexed { index, v ->
            v.animate().cancel()
            v.alpha = 0f
            v.translationY = 14f
            v.animate()
                .alpha(1f)
                .translationY(0f)
                .setStartDelay(index * 28L)
                .setDuration(200L)
                .start()
        }
    }

    private fun resetMiniOptionStyles() {
        val normalBg = R.drawable.bg_search_bar
        btnMiniOptA.setBackgroundResource(normalBg)
        btnMiniOptB.setBackgroundResource(normalBg)
        btnMiniOptC.setBackgroundResource(normalBg)
        btnMiniOptD.setBackgroundResource(normalBg)

        btnMiniOptA.isEnabled = true
        btnMiniOptB.isEnabled = true
        btnMiniOptC.isEnabled = true
        btnMiniOptD.isEnabled = true
    }

    private fun checkMiniAnswer(option: String) {
        if (miniAnswered) return
        val q = currentMiniQuestion ?: return
        miniAnswered = true

        val isCorrect = option.equals(q.dapAnDung, ignoreCase = true)

        if (isCorrect) {
            tvMiniExplanationResult.text = "CHÍNH XÁC!"
            tvMiniExplanationResult.setTextColor(Color.parseColor("#10B981"))
        } else {
            tvMiniExplanationResult.text = "CHƯA CHÍNH XÁC! (Đáp án đúng: ${q.dapAnDung})"
            tvMiniExplanationResult.setTextColor(Color.parseColor("#EF4444"))
        }

        val greenBg = R.drawable.bg_badge_gold
        val redBg = R.drawable.bg_badge_red

        when (option) {
            "A" -> btnMiniOptA.setBackgroundResource(if (isCorrect) greenBg else redBg)
            "B" -> btnMiniOptB.setBackgroundResource(if (isCorrect) greenBg else redBg)
            "C" -> btnMiniOptC.setBackgroundResource(if (isCorrect) greenBg else redBg)
            "D" -> btnMiniOptD.setBackgroundResource(if (isCorrect) greenBg else redBg)
        }

        if (!isCorrect) {
            when (q.dapAnDung.uppercase()) {
                "A" -> btnMiniOptA.setBackgroundResource(greenBg)
                "B" -> btnMiniOptB.setBackgroundResource(greenBg)
                "C" -> btnMiniOptC.setBackgroundResource(greenBg)
                "D" -> btnMiniOptD.setBackgroundResource(greenBg)
            }
        }

        btnMiniOptA.isEnabled = false
        btnMiniOptB.isEnabled = false
        btnMiniOptC.isEnabled = false
        btnMiniOptD.isEnabled = false

        tvMiniExplanationText.text = q.giaiThich ?: "Không có giải thích chi tiết."
        layoutMiniExplanation.visibility = View.VISIBLE
    }

    private fun loadRecommendedFirstEventsOffline() {
        containerRecommendedEvents.removeAllViews()

        lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(requireContext())
            val allEvents = dbHelper.getAllOfflineStreamItems()
            val recommended = allEvents.filter { !it.thumbnail_url.isNullOrBlank() }.take(5)

            withContext(Dispatchers.Main) {
                if (!isAdded) return@withContext
                for (item in recommended) {
                    containerRecommendedEvents.addView(createRecommendedEventCard(item.id, item.ten_sukien ?: "Sự kiện", item.thumbnail_url))
                }
            }
        }
    }

    private fun createContinueReadingCard(item: RecentReadingItemDto): View {
        val density = resources.displayMetrics.density
        val cardView = MaterialCardView(requireContext()).apply {
            layoutParams = LinearLayout.LayoutParams(
                (200 * density).toInt(),
                (170 * density).toInt()
            ).apply {
                setMargins(0, 0, (12 * density).toInt(), 0)
            }
            setCardBackgroundColor(ContextCompat.getColor(requireContext(), R.color.app_card))
            strokeColor = ContextCompat.getColor(requireContext(), R.color.app_stroke)
            strokeWidth = (1 * density).toInt()
            radius = 16 * density
            isClickable = true
            isFocusable = true
            rippleColor = ColorStateList.valueOf(ContextCompat.getColor(requireContext(), R.color.app_accent))

            val layout = LinearLayout(requireContext()).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.MATCH_PARENT
                )
                orientation = LinearLayout.VERTICAL
                val paddingPx = (12 * density).toInt()
                setPadding(paddingPx, paddingPx, paddingPx, paddingPx)

                val tvTitle = TextView(requireContext()).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        0,
                        1f
                    )
                    gravity = Gravity.CENTER
                    text = item.tenSukien
                    setTextColor(ContextCompat.getColor(requireContext(), R.color.app_text_primary))
                    textSize = 14f
                    setTypeface(null, Typeface.BOLD)
                }

                val displayPercent = if (item.daHoanThanh) 100 else item.phanTramHoanThanh.toInt().coerceIn(0, 100)

                val tvPercent = TextView(requireContext()).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.WRAP_CONTENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply {
                        topMargin = (8 * density).toInt()
                    }
                    val statusStr = if (item.daHoanThanh) " (Đã đọc xong)" else ""
                    text = "Đã đọc ${displayPercent}%$statusStr"
                    setTextColor(ContextCompat.getColor(requireContext(), R.color.app_text_secondary))
                    textSize = 11f
                }

                val pb = ProgressBar(
                    requireContext(),
                    null,
                    android.R.attr.progressBarStyleHorizontal
                ).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        (6 * density).toInt()
                    ).apply {
                        topMargin = (4 * density).toInt()
                    }
                    max = 100
                    progress = displayPercent
                    progressTintList = ColorStateList.valueOf(ContextCompat.getColor(requireContext(), R.color.app_accent))
                }

                addView(tvTitle)
                addView(tvPercent)
                addView(pb)
            }
            addView(layout)

            setOnClickListener {
                val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                    putExtra("EXTRA_EVENT_ID", item.idSukien)
                }
                startActivity(intent)
            }
        }
        return cardView
    }

    private fun createRecommendedEventCard(eventId: Int, title: String, thumbnailUrl: String?): View {
        val density = resources.displayMetrics.density
        val cardView = MaterialCardView(requireContext()).apply {
            layoutParams = LinearLayout.LayoutParams(
                (200 * density).toInt(),
                (170 * density).toInt()
            ).apply {
                setMargins(0, 0, (12 * density).toInt(), 0)
            }
            setCardBackgroundColor(ContextCompat.getColor(requireContext(), R.color.app_card))
            strokeColor = ContextCompat.getColor(requireContext(), R.color.app_stroke)
            strokeWidth = (1 * density).toInt()
            radius = 16 * density
            isClickable = true
            isFocusable = true
            rippleColor = ColorStateList.valueOf(ContextCompat.getColor(requireContext(), R.color.app_accent))

            val layout = LinearLayout(requireContext()).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.MATCH_PARENT
                )
                orientation = LinearLayout.VERTICAL
            }

            val ivThumb = ImageView(requireContext()).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    (100 * density).toInt()
                )
                scaleType = ImageView.ScaleType.CENTER_CROP
            }

            if (!thumbnailUrl.isNullOrBlank()) {
                Glide.with(this@HomeFragment)
                    .load(thumbnailUrl)
                    .override(400, 260)
                    .dontAnimate()
                    .centerCrop()
                    .diskCacheStrategy(DiskCacheStrategy.ALL)
                    .placeholder(R.drawable.ic_temple)
                    .into(ivThumb)
            } else {
                ivThumb.setImageResource(R.drawable.ic_temple)
            }

            val tvTitle = TextView(requireContext()).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.MATCH_PARENT
                )
                val paddingPx = (10 * density).toInt()
                setPadding(paddingPx, paddingPx, paddingPx, paddingPx)
                gravity = Gravity.CENTER
                text = title
                setTextColor(ContextCompat.getColor(requireContext(), R.color.app_text_primary))
                textSize = 13f
                setTypeface(Typeface.SERIF, Typeface.BOLD)
                maxLines = 2
            }

            layout.addView(ivThumb)
            layout.addView(tvTitle)
            addView(layout)

            setOnClickListener {
                val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                    putExtra("EXTRA_EVENT_ID", eventId)
                }
                startActivity(intent)
            }
        }
        return cardView
    }


    private fun performRandomTravel() {
        lifecycleScope.launch {
            try {
                val randomEv = RetrofitClient.homeContextApi.getRandomEvent()
                Toast.makeText(requireContext(), "Du hành ngẫu nhiên đến: ${randomEv.ten_sukien}", Toast.LENGTH_SHORT).show()
                val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                    putExtra("EXTRA_EVENT_ID", randomEv.id)
                }
                startActivity(intent)
            } catch (e: Exception) {
                Log.w("HomeFragment", "Online random event failed, using offline DB", e)
                performRandomTravelOffline()
            }
        }
    }

    private fun performRandomTravelOffline() {
        lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(requireContext())
            val allEvents = dbHelper.getAllOfflineStreamItems()
            val eventsWithThumb = allEvents.filter { !it.thumbnail_url.isNullOrBlank() }
            val pool = if (eventsWithThumb.isNotEmpty()) eventsWithThumb else allEvents

            val randomEv = pool.randomOrNull()
            withContext(Dispatchers.Main) {
                if (!isAdded) return@withContext
                if (randomEv != null) {
                    Toast.makeText(requireContext(), "Du hành ngẫu nhiên đến: ${randomEv.ten_sukien}", Toast.LENGTH_SHORT).show()
                    val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                        putExtra("EXTRA_EVENT_ID", randomEv.id)
                    }
                    startActivity(intent)
                } else {
                    Toast.makeText(requireContext(), "Chưa có dữ liệu sự kiện để du hành", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }
}
