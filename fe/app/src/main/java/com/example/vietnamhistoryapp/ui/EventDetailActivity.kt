package com.example.vietnamhistoryapp.ui

import android.animation.ValueAnimator
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.util.Log
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.RelativeLayout
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.widget.NestedScrollView
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.RecyclerView
import com.bumptech.glide.Glide
import com.bumptech.glide.load.engine.DiskCacheStrategy
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.local.OfflineDatabaseHelper
import com.example.vietnamhistoryapp.data.model.CommentCreateRequest
import com.example.vietnamhistoryapp.data.model.CommentDto
import com.example.vietnamhistoryapp.data.model.CommentUpdateRequest
import com.example.vietnamhistoryapp.data.model.EventDetailResponse
import com.example.vietnamhistoryapp.data.model.EventMediaDto
import com.example.vietnamhistoryapp.data.model.EventQuizResponse
import com.example.vietnamhistoryapp.data.model.OfflineEventDto
import com.example.vietnamhistoryapp.data.model.OfflinePackResponse
import com.example.vietnamhistoryapp.data.model.QuestionDto
import com.example.vietnamhistoryapp.data.model.QuizResultCreateRequest
import com.example.vietnamhistoryapp.data.model.ReadingProgressRequest
import com.example.vietnamhistoryapp.data.model.RelatedEventNodeDto
import com.example.vietnamhistoryapp.MainActivity
import com.example.vietnamhistoryapp.data.pref.BookmarkItem
import com.example.vietnamhistoryapp.data.pref.BookmarkManager
import com.example.vietnamhistoryapp.data.pref.SessionManager
import com.example.vietnamhistoryapp.data.repository.BookmarkRepository
import com.example.vietnamhistoryapp.data.pref.ThemeManager
import com.example.vietnamhistoryapp.utils.MotionUtils.applyPressBounce
import com.example.vietnamhistoryapp.utils.MotionUtils.playPopEffect
import android.graphics.Typeface
import com.google.android.material.card.MaterialCardView
import androidx.core.content.ContextCompat
import com.example.vietnamhistoryapp.data.model.StreamEventItem
import com.example.vietnamhistoryapp.ui.adapters.CommentsAdapter
import com.example.vietnamhistoryapp.ui.adapters.EventMediaAdapter
import com.example.vietnamhistoryapp.utils.DateFormatterUtils
import kotlinx.coroutines.withContext
import com.example.vietnamhistoryapp.utils.WikiLinkTextHelper
import com.google.android.material.tabs.TabLayout
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

class EventDetailActivity : AppCompatActivity() {

    private lateinit var btnBack: ImageView
    private lateinit var btnBookmark: ImageView
    private lateinit var btnShare: ImageView
    private lateinit var layoutStickyTopBar: RelativeLayout
    private lateinit var tvStickyTitle: TextView
    private lateinit var progressBar: ProgressBar
    private lateinit var scrollViewContent: NestedScrollView
    private lateinit var frameHero: FrameLayout
    private lateinit var ivHeroImage: ImageView
    private lateinit var tvEventTitle: TextView
    private lateinit var tvEventYear: TextView
    private lateinit var tabLayout: TabLayout
    private lateinit var tvDateBadge: TextView
    private lateinit var layoutArticleBlocks: LinearLayout

    // Event Quiz Views
    private lateinit var btnStartEventQuiz: Button
    private lateinit var progressBarEvQuiz: ProgressBar
    private lateinit var cardEventQuiz: View
    private lateinit var tvEvQuizQuestionNumber: TextView
    private lateinit var tvEvQuizQuestionText: TextView
    private lateinit var btnEvOptionA: Button
    private lateinit var btnEvOptionB: Button
    private lateinit var btnEvOptionC: Button
    private lateinit var btnEvOptionD: Button
    private lateinit var layoutEvQuizExplanation: LinearLayout
    private lateinit var tvEvQuizExplanationResult: TextView
    private lateinit var tvEvQuizExplanationText: TextView
    private lateinit var btnEvQuizNextQuestion: Button

    // Media tab views (Tab 1: TƯ LIỆU)
    private lateinit var layoutMainContent: LinearLayout
    private lateinit var layoutMediaContainer: LinearLayout
    private lateinit var tvNoMedia: TextView
    private lateinit var rvMedia: RecyclerView
    private lateinit var eventMediaAdapter: EventMediaAdapter

    // Comments tab views (Tab 2: BÌNH LUẬN)
    private lateinit var layoutCommentsContainer: LinearLayout
    private lateinit var etCommentInput: EditText
    private lateinit var btnSendComment: Button
    private lateinit var progressBarComments: ProgressBar
    private lateinit var tvNoComments: TextView
    private lateinit var rvComments: RecyclerView
    private lateinit var commentsAdapter: CommentsAdapter

    private lateinit var sessionManager: SessionManager
    private lateinit var bookmarkManager: BookmarkManager
    private var currentEventDetail: EventDetailResponse? = null
    private var isBookmarked = false
    private var currentEventId: Int = -1
    private var currentImageUrl: String? = null
    private var isHeroExpanded90Percent = false

    // Reading progress tracking state
    private var currentScrollY = 0
    private var maxPercentReached = 0.0
    private var isCompletedReading = false

    // Font size setting for article text
    private var articleFontSizeSp: Float = 15f

    // Quiz State
    private var evQuestions: List<QuestionDto> = emptyList()
    private var evCurrentIndex = 0
    private var evCorrectCount = 0
    private var evAnswered = false
    private val evSelectedAnswers = mutableMapOf<String, String>()

    // 2-level Comment Reply State & Live Polling
    private var replyingToComment: CommentDto? = null
    private var commentPollingJob: kotlinx.coroutines.Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        ThemeManager.applySavedTheme(this)
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_event_detail)

        val readerPrefs = getSharedPreferences("READER_PREFS", MODE_PRIVATE)
        articleFontSizeSp = readerPrefs.getFloat("KEY_FONT_SIZE_SP", 15f).coerceIn(13f, 22f)

        currentEventId = intent.getIntExtra("EXTRA_EVENT_ID", -1)
        if (currentEventId == -1) {
            Toast.makeText(this, "Không tìm thấy thông tin sự kiện", Toast.LENGTH_SHORT).show()
            finish()
            return
        }

        sessionManager = SessionManager(this)
        bookmarkManager = BookmarkManager(this)

        initViews()
        setupTabs()
        setupImageToggle()
        setupScrollListener()
        setupEventQuiz()
        setupMediaView()
        setupCommentsView()
        loadEventDetail(currentEventId)

        if (intent.getBooleanExtra("EXTRA_OPEN_COMMENTS_TAB", false)) {
            tabLayout.post {
                tabLayout.getTabAt(2)?.select()
            }
        }
    }

    private fun initViews() {
        btnBack = findViewById(R.id.btnBack)
        btnBookmark = findViewById(R.id.btnBookmark)
        btnShare = findViewById(R.id.btnShare)
        layoutStickyTopBar = findViewById(R.id.layoutStickyTopBar)
        tvStickyTitle = findViewById(R.id.tvStickyTitle)
        progressBar = findViewById(R.id.progressBar)
        scrollViewContent = findViewById(R.id.scrollViewContent)
        frameHero = findViewById(R.id.frameHero)
        ivHeroImage = findViewById(R.id.ivHeroImage)
        tvEventTitle = findViewById(R.id.tvEventTitle)
        tvEventYear = findViewById(R.id.tvEventYear)
        tabLayout = findViewById(R.id.tabLayout)
        tvDateBadge = findViewById(R.id.tvDateBadge)
        layoutArticleBlocks = findViewById(R.id.layoutArticleBlocks)

        btnStartEventQuiz = findViewById(R.id.btnStartEventQuiz)
        progressBarEvQuiz = findViewById(R.id.progressBarEvQuiz)
        cardEventQuiz = findViewById(R.id.cardEventQuiz)
        tvEvQuizQuestionNumber = findViewById(R.id.tvEvQuizQuestionNumber)
        tvEvQuizQuestionText = findViewById(R.id.tvEvQuizQuestionText)
        btnEvOptionA = findViewById(R.id.btnEvOptionA)
        btnEvOptionB = findViewById(R.id.btnEvOptionB)
        btnEvOptionC = findViewById(R.id.btnEvOptionC)
        btnEvOptionD = findViewById(R.id.btnEvOptionD)
        layoutEvQuizExplanation = findViewById(R.id.layoutEvQuizExplanation)
        tvEvQuizExplanationResult = findViewById(R.id.tvEvQuizExplanationResult)
        tvEvQuizExplanationText = findViewById(R.id.tvEvQuizExplanationText)
        btnEvQuizNextQuestion = findViewById(R.id.btnEvQuizNextQuestion)

        layoutMainContent = findViewById(R.id.layoutMainContent)
        layoutMediaContainer = findViewById(R.id.layoutMediaContainer)
        tvNoMedia = findViewById(R.id.tvNoMedia)
        rvMedia = findViewById(R.id.rvMedia)

        layoutCommentsContainer = findViewById(R.id.layoutCommentsContainer)
        etCommentInput = findViewById(R.id.etCommentInput)
        btnSendComment = findViewById(R.id.btnSendComment)
        progressBarComments = findViewById(R.id.progressBarComments)
        tvNoComments = findViewById(R.id.tvNoComments)
        rvComments = findViewById(R.id.rvComments)

        btnBack.setOnClickListener { finish() }

        btnBookmark.setOnClickListener {
            btnBookmark.playPopEffect()
            val detail = currentEventDetail
            val title = detail?.ten_sukien ?: tvEventTitle.text.toString()
            val year = detail?.nam_dien_ra
            val thumb = detail?.media?.firstOrNull()?.url_link ?: currentImageUrl
            val eraId = detail?.giai_doan?.id
            val eraName = detail?.giai_doan?.ten_giai_doan

            lifecycleScope.launch {
                val repository = BookmarkRepository(this@EventDetailActivity)
                isBookmarked = repository.toggleBookmark(currentEventId, title, year, thumb, eraId, eraName)
                val msg = if (isBookmarked) "Đã lưu sự kiện vào yêu thích" else "Đã bỏ lưu sự kiện"
                Toast.makeText(this@EventDetailActivity, msg, Toast.LENGTH_SHORT).show()
                btnBookmark.alpha = if (isBookmarked) 1.0f else 0.5f
            }
        }

        btnShare.setOnClickListener {
            val detail = currentEventDetail ?: return@setOnClickListener
            val title = detail.ten_sukien ?: tvEventTitle.text.toString()
            val yearStr = DateFormatterUtils.formatYear(detail.nam_dien_ra ?: 0)
            val shareText = "$title ($yearStr)\n\n${detail.noi_dung_tom_tat ?: ""}"
            val shareIntent = Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_SUBJECT, title)
                putExtra(Intent.EXTRA_TEXT, shareText)
            }
            startActivity(Intent.createChooser(shareIntent, "Chia sẻ sự kiện qua..."))
        }

        val btnFontMenu = findViewById<TextView>(R.id.btnFontMenu)
        val cardFontControls = findViewById<View>(R.id.cardFontControls)
        val tvCurrentFontSize = findViewById<TextView>(R.id.tvCurrentFontSize)
        val btnFontDecrease = findViewById<TextView>(R.id.btnFontDecrease)
        val btnFontIncrease = findViewById<TextView>(R.id.btnFontIncrease)

        tvCurrentFontSize?.text = "${articleFontSizeSp.toInt()}sp"

        btnFontMenu?.setOnClickListener {
            if (cardFontControls != null) {
                cardFontControls.visibility = if (cardFontControls.visibility == View.VISIBLE) View.GONE else View.VISIBLE
            }
        }

        btnFontDecrease?.setOnClickListener {
            articleFontSizeSp = (articleFontSizeSp - 1.5f).coerceIn(13f, 22f)
            tvCurrentFontSize?.text = "${articleFontSizeSp.toInt()}sp"
            saveArticleFontSize(articleFontSizeSp)
            updateArticleFontSizeInstantly()
        }

        btnFontIncrease?.setOnClickListener {
            articleFontSizeSp = (articleFontSizeSp + 1.5f).coerceIn(13f, 22f)
            tvCurrentFontSize?.text = "${articleFontSizeSp.toInt()}sp"
            saveArticleFontSize(articleFontSizeSp)
            updateArticleFontSizeInstantly()
        }
    }

    private fun saveArticleFontSize(sizeSp: Float) {
        getSharedPreferences("READER_PREFS", MODE_PRIVATE).edit()
            .putFloat("KEY_FONT_SIZE_SP", sizeSp)
            .apply()
    }

    private fun updateArticleFontSizeInstantly() {
        for (i in 0 until layoutArticleBlocks.childCount) {
            val child = layoutArticleBlocks.getChildAt(i)
            if (child is TextView) {
                child.textSize = articleFontSizeSp
            }
        }
    }

    private fun setupMediaView() {
        eventMediaAdapter = EventMediaAdapter { mediaItem ->
            handleMediaItemClick(mediaItem)
        }
        rvMedia.adapter = eventMediaAdapter
    }

    private fun handleMediaItemClick(mediaItem: EventMediaDto) {
        val url = mediaItem.url_link ?: return
        if (mediaItem.loai_media == "YOUTUBE_VIDEO") {
            val videoId = extractYouTubeVideoId(url)
            if (videoId.isNotEmpty()) {
                val dialog = YoutubePlayerDialog.newInstance(videoId, mediaItem.tieu_de, url)
                dialog.show(supportFragmentManager, "YoutubePlayer")
            } else {
                try {
                    val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
                    startActivity(intent)
                } catch (e: Exception) {
                    Log.e("EventDetailActivity", "Error opening video link", e)
                    Toast.makeText(this, "Không thể mở video lúc này.", Toast.LENGTH_SHORT).show()
                }
            }
        } else if (mediaItem.loai_media == "IMAGE") {
            val title = mediaItem.tieu_de ?: tvEventTitle.text.toString()
            val dialog = FullScreenImageDialog.newInstance(url, title)
            dialog.show(supportFragmentManager, "FullScreenImage")
        }
    }

    private fun extractYouTubeVideoId(url: String): String {
        val pattern = "(?<=watch\\?v=|/videos/|embed/|youtu.be/|/v/|/e/|watch\\?v%3D|watch\\?app=desktop&v=)[^#&?]*"
        val regex = Regex(pattern)
        val match = regex.find(url)
        return match?.value ?: ""
    }

    private fun setupScrollListener() {
        scrollViewContent.setOnScrollChangeListener(NestedScrollView.OnScrollChangeListener { v, _, scrollY, _, _ ->
            currentScrollY = scrollY
            val childHeight = v.getChildAt(0)?.height ?: 1
            val rawMaxScroll = childHeight - v.height

            if (rawMaxScroll <= 50) {
                // Bài viết ngắn thấy trọn trong 1 màn hình
                maxPercentReached = 100.0
                isCompletedReading = true
            } else {
                val percent = ((scrollY.toDouble() / rawMaxScroll) * 100.0).coerceIn(0.0, 100.0)
                maxPercentReached = maxOf(maxPercentReached, percent)

                if (maxPercentReached >= 85.0 || scrollY >= rawMaxScroll - 50) {
                    isCompletedReading = true
                    maxPercentReached = 100.0
                }
            }

            if (scrollY > 250) {
                layoutStickyTopBar.setBackgroundColor(Color.parseColor("#E60F172A"))
                tvStickyTitle.alpha = 1.0f
            } else {
                layoutStickyTopBar.setBackgroundColor(Color.TRANSPARENT)
                tvStickyTitle.alpha = 0.0f
            }
        })
    }

    private fun checkAndRestoreReadingProgress(eventId: Int) {
        val userId = sessionManager.getUserId() ?: return
        val dbHelper = OfflineDatabaseHelper(this)

        // 1. Đọc từ SQLite trước để khôi phục tức thì <100ms
        val localProgress = dbHelper.getLocalReadingProgress(userId, eventId)
        if (localProgress != null) {
            maxPercentReached = maxOf(maxPercentReached, localProgress.phanTramHoanThanh)
            if (localProgress.daHoanThanh || localProgress.quizUnlocked || maxPercentReached >= 85.0) {
                isCompletedReading = true
                maxPercentReached = 100.0
            }
            if (localProgress.toaDoScroll > 0) {
                scrollViewContent.post {
                    scrollViewContent.smoothScrollTo(0, localProgress.toaDoScroll)
                }
                Toast.makeText(this, "Đã khôi phục vị trí đọc (${maxPercentReached.toInt()}%)", Toast.LENGTH_SHORT).show()
            }
        }

        // 2. Nếu có mạng, đồng bộ thêm từ API
        lifecycleScope.launch {
            try {
                val progress = RetrofitClient.readingProgressApi.getEventReadingProgress(userId, eventId)
                maxPercentReached = maxOf(maxPercentReached, progress.phanTramHoanThanh)
                if (progress.daHoanThanh || progress.quizUnlocked || maxPercentReached >= 85.0) {
                    isCompletedReading = true
                    maxPercentReached = 100.0
                }
                if (progress.toaDoScroll > 0 && localProgress == null) {
                    scrollViewContent.post {
                        scrollViewContent.smoothScrollTo(0, progress.toaDoScroll)
                    }
                    Toast.makeText(this@EventDetailActivity, "Đã khôi phục vị trí đọc từ Server (${maxPercentReached.toInt()}%)", Toast.LENGTH_SHORT).show()
                }
            } catch (e: Exception) {
                Log.w("EventDetailActivity", "No online progress found for event $eventId", e)
            }
        }
    }

    override fun onResume() {
        super.onResume()
        updateCommentAuthUi()
        if (::tabLayout.isInitialized && tabLayout.selectedTabPosition == 2) {
            loadComments(currentEventId, silent = true)
            startCommentPolling()
        }
    }

    override fun onPause() {
        super.onPause()
        commentPollingJob?.cancel()
        saveReadingProgressOnExit()
    }

    override fun finish() {
        super.finish()
        @Suppress("DEPRECATION")
        overridePendingTransition(R.anim.slide_in_left, R.anim.slide_out_right)
    }

    private fun saveReadingProgressOnExit() {
        val userId = sessionManager.getUserId()
        if (userId.isNullOrBlank() || userId == "GUEST" || currentEventId == -1) return

        if (isCompletedReading || maxPercentReached >= 85.0) {
            isCompletedReading = true
            maxPercentReached = 100.0
        }

        val dbHelper = OfflineDatabaseHelper(this)

        // Bước 1: Luôn lưu ngay vào SQLite local (is_synced = 0)
        dbHelper.saveLocalReadingProgress(
            userId = userId,
            eventId = currentEventId,
            scrollY = currentScrollY,
            percent = maxPercentReached,
            completed = isCompletedReading,
            isSynced = false
        )

        // Bước 2: Thử gọi API đẩy lên server. Nếu 200 OK -> đánh dấu is_synced = 1
        val request = ReadingProgressRequest(
            idUser = userId,
            idSukien = currentEventId,
            toaDoScroll = currentScrollY,
            phanTramHoanThanh = maxPercentReached,
            daHoanThanh = isCompletedReading
        )

        CoroutineScope(Dispatchers.IO).launch {
            try {
                RetrofitClient.readingProgressApi.saveReadingProgress(request)
                dbHelper.markReadingProgressSynced(userId, currentEventId)
                Log.d("EventDetailActivity", "Successfully saved & marked reading progress synced for event $currentEventId")
            } catch (e: Exception) {
                Log.w("EventDetailActivity", "Saved reading progress locally (offline). Will sync when online.", e)
            }
        }
    }

    private fun setupEventQuiz() {
        btnStartEventQuiz.setOnClickListener {
            loadAndStartEventQuiz()
        }

        btnEvOptionA.applyPressBounce(0.97f)
        btnEvOptionB.applyPressBounce(0.97f)
        btnEvOptionC.applyPressBounce(0.97f)
        btnEvOptionD.applyPressBounce(0.97f)
        btnEvOptionA.setOnClickListener { checkEvAnswer("A") }
        btnEvOptionB.setOnClickListener { checkEvAnswer("B") }
        btnEvOptionC.setOnClickListener { checkEvAnswer("C") }
        btnEvOptionD.setOnClickListener { checkEvAnswer("D") }

        btnEvQuizNextQuestion.setOnClickListener {
            evCurrentIndex++
            displayEvQuestion(evCurrentIndex)
        }
    }

    private fun loadAndStartEventQuiz() {
        progressBarEvQuiz.visibility = View.VISIBLE
        cardEventQuiz.visibility = View.GONE

        lifecycleScope.launch {
            try {
                val userId = sessionManager.getUserId()?.takeIf { it.isNotBlank() && it != "GUEST" }
                var restoredFromProgress = false
                evSelectedAnswers.clear()

                if (userId != null) {
                    try {
                        val saved = RetrofitClient.quizCommentApi.getUserQuizProgress(
                            userId = userId,
                            loaiQuiz = "EVENT_QUIZ",
                            eventId = currentEventId,
                            includeQuestions = true
                        )
                        if (saved.hasProgress && saved.questions.isNotEmpty() && saved.currentIndex < saved.questions.size) {
                            evQuestions = saved.questions
                            evCurrentIndex = saved.currentIndex.coerceIn(0, evQuestions.size - 1)
                            evSelectedAnswers.putAll(saved.answers)
                            evCorrectCount = evQuestions.count { q ->
                                val ans = evSelectedAnswers[q.id.toString()]
                                ans != null && ans.equals(q.dapAnDung, ignoreCase = true)
                            }
                            restoredFromProgress = true
                        }
                    } catch (e: Exception) {
                        Log.w("EventDetailActivity", "Could not fetch saved quiz progress", e)
                    }
                }

                if (!restoredFromProgress) {
                    val quizResp = try {
                        RetrofitClient.quizCommentApi.getEventQuiz(currentEventId)
                    } catch (e: retrofit2.HttpException) {
                        if (e.code() == 404) null else throw e
                    }
                    evQuestions = quizResp?.questions ?: emptyList()
                    evCurrentIndex = 0
                    evCorrectCount = 0
                }

                progressBarEvQuiz.visibility = View.GONE

                if (evQuestions.isEmpty()) {
                    Toast.makeText(this@EventDetailActivity, "Sự kiện này chưa có câu hỏi Quiz", Toast.LENGTH_SHORT).show()
                    return@launch
                }

                cardEventQuiz.visibility = View.VISIBLE
                displayEvQuestion(evCurrentIndex)
                if (restoredFromProgress) {
                    Toast.makeText(
                        this@EventDetailActivity,
                        "Tiếp tục làm Quiz từ câu ${evCurrentIndex + 1}/${evQuestions.size}",
                        Toast.LENGTH_SHORT
                    ).show()
                }

                scrollViewContent.post {
                    scrollViewContent.smoothScrollTo(0, cardEventQuiz.top)
                }
            } catch (e: Exception) {
                Log.e("EventDetailActivity", "Error loading event quiz from API, trying offline DB", e)
                val offlineQuiz = OfflineDatabaseHelper(this@EventDetailActivity).getOfflineEventQuiz(currentEventId)
                if (offlineQuiz.isNotEmpty()) {
                    evQuestions = offlineQuiz
                    progressBarEvQuiz.visibility = View.GONE
                    evCurrentIndex = 0
                    evCorrectCount = 0
                    cardEventQuiz.visibility = View.VISIBLE
                    displayEvQuestion(0)
                    Toast.makeText(this@EventDetailActivity, "Đang làm Quiz Ngoại tuyến", Toast.LENGTH_SHORT).show()
                } else {
                    progressBarEvQuiz.visibility = View.GONE
                    Toast.makeText(this@EventDetailActivity, "Không thể tải Quiz lúc này.", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun displayEvQuestion(index: Int) {
        if (index >= evQuestions.size) {
            finishEventQuiz()
            return
        }

        val q = evQuestions[index]
        evAnswered = false

        tvEvQuizQuestionNumber.text = "Câu ${index + 1}/${evQuestions.size}"
        tvEvQuizQuestionText.text = q.cauHoi

        btnEvOptionA.text = "A. ${q.dapAnA}"
        btnEvOptionB.text = "B. ${q.dapAnB}"
        btnEvOptionC.text = "C. ${q.dapAnC}"
        btnEvOptionD.text = "D. ${q.dapAnD}"

        resetEvOptionStyles()
        layoutEvQuizExplanation.visibility = View.GONE
        btnEvQuizNextQuestion.visibility = View.GONE
    }

    private fun resetEvOptionStyles() {
        val normalBg = R.drawable.bg_search_bar
        btnEvOptionA.setBackgroundResource(normalBg)
        btnEvOptionB.setBackgroundResource(normalBg)
        btnEvOptionC.setBackgroundResource(normalBg)
        btnEvOptionD.setBackgroundResource(normalBg)

        btnEvOptionA.isEnabled = true
        btnEvOptionB.isEnabled = true
        btnEvOptionC.isEnabled = true
        btnEvOptionD.isEnabled = true
    }

    private fun checkEvAnswer(option: String) {
        if (evAnswered) return
        evAnswered = true

        val q = evQuestions[evCurrentIndex]
        val isCorrect = option.equals(q.dapAnDung, ignoreCase = true)

        if (isCorrect) {
            evCorrectCount++
            tvEvQuizExplanationResult.text = "CHÍNH XÁC!"
            tvEvQuizExplanationResult.setTextColor(Color.parseColor("#10B981"))
        } else {
            tvEvQuizExplanationResult.text = "CHƯA CHÍNH XÁC! (Đáp án đúng: ${q.dapAnDung})"
            tvEvQuizExplanationResult.setTextColor(Color.parseColor("#EF4444"))
        }

        val greenBg = R.drawable.bg_badge_gold
        val redBg = R.drawable.bg_badge_red

        when (option) {
            "A" -> btnEvOptionA.setBackgroundResource(if (isCorrect) greenBg else redBg)
            "B" -> btnEvOptionB.setBackgroundResource(if (isCorrect) greenBg else redBg)
            "C" -> btnEvOptionC.setBackgroundResource(if (isCorrect) greenBg else redBg)
            "D" -> btnEvOptionD.setBackgroundResource(if (isCorrect) greenBg else redBg)
        }

        if (!isCorrect) {
            when (q.dapAnDung.uppercase()) {
                "A" -> btnEvOptionA.setBackgroundResource(greenBg)
                "B" -> btnEvOptionB.setBackgroundResource(greenBg)
                "C" -> btnEvOptionC.setBackgroundResource(greenBg)
                "D" -> btnEvOptionD.setBackgroundResource(greenBg)
            }
        }

        btnEvOptionA.isEnabled = false
        btnEvOptionB.isEnabled = false
        btnEvOptionC.isEnabled = false
        btnEvOptionD.isEnabled = false

        tvEvQuizExplanationText.text = q.giaiThich ?: "Không có giải thích chi tiết."
        layoutEvQuizExplanation.visibility = View.VISIBLE
        btnEvQuizNextQuestion.visibility = View.VISIBLE

        // Tự động lưu tiến độ làm dở Quiz lên server để khôi phục nếu thoát ra giữa chừng
        evSelectedAnswers[q.id.toString()] = option.uppercase()
        val userId = sessionManager.getUserId()?.takeIf { it.isNotBlank() && it != "GUEST" }
        if (userId != null && evCurrentIndex + 1 < evQuestions.size) {
            val nextIdx = evCurrentIndex + 1
            val qIds = evQuestions.map { it.id }
            val answersCopy = HashMap(evSelectedAnswers)
            lifecycleScope.launch(Dispatchers.IO) {
                try {
                    RetrofitClient.quizCommentApi.saveQuizProgress(
                        com.example.vietnamhistoryapp.data.model.QuizProgressUpsertRequest(
                            idUser = userId,
                            loaiQuiz = "EVENT_QUIZ",
                            idSukien = currentEventId,
                            currentIndex = nextIdx,
                            tongSoCau = evQuestions.size,
                            questionIds = qIds,
                            answers = answersCopy
                        )
                    )
                } catch (e: Exception) {
                    Log.w("EventDetailActivity", "Could not save quiz progress", e)
                }
            }
        }
    }

    private fun finishEventQuiz() {
        cardEventQuiz.visibility = View.GONE
        val total = evQuestions.size
        val percentage = (evCorrectCount.toDouble() / total) * 100.0
        Toast.makeText(this, "Hoàn thành Quiz Sự kiện! Đúng $evCorrectCount/$total câu (${String.format("%.0f%%", percentage)})", Toast.LENGTH_LONG).show()
        evSelectedAnswers.clear()

        val userId = sessionManager.getUserId() ?: "ANONYMOUS_USER"
        lifecycleScope.launch {
            try {
                val request = QuizResultCreateRequest(
                    idUser = userId,
                    idSukien = currentEventId,
                    loaiQuiz = "EVENT_QUIZ",
                    diemSo = evCorrectCount,
                    tongSoCau = total,
                    danhGia = if (percentage >= 80) "Đạt" else "Chưa đạt"
                )
                RetrofitClient.quizCommentApi.saveQuizResult(request)
                if (userId != "ANONYMOUS_USER" && userId != "GUEST") {
                    try {
                        RetrofitClient.quizCommentApi.deleteQuizProgress(
                            userId = userId,
                            loaiQuiz = "EVENT_QUIZ",
                            eventId = currentEventId
                        )
                    } catch (_: Exception) {}
                }
            } catch (e: Exception) {
                Log.e("EventDetailActivity", "Error saving event quiz result", e)
            }
        }
    }

    private fun isLoggedInUser(): Boolean {
        val uid = sessionManager.getUserId()
        return !uid.isNullOrBlank() && uid != "GUEST" && uid != "ANONYMOUS_USER"
    }

    private fun showLoginRequiredForComment() {
        androidx.appcompat.app.AlertDialog.Builder(this)
            .setTitle("Yêu cầu đăng nhập")
            .setMessage("Bạn cần đăng nhập tài khoản để bình luận hoặc trả lời bình luận.")
            .setPositiveButton("Đăng nhập") { _, _ ->
                startActivity(Intent(this, com.example.vietnamhistoryapp.views.LoginActivity::class.java))
            }
            .setNegativeButton("Đóng", null)
            .show()
    }

    private fun updateCommentAuthUi() {
        if (!::etCommentInput.isInitialized) return
        if (isLoggedInUser()) {
            etCommentInput.isFocusable = true
            etCommentInput.isFocusableInTouchMode = true
            if (replyingToComment == null) {
                etCommentInput.hint = "Viết bình luận của bạn..."
            }
            btnSendComment.alpha = 1.0f
        } else {
            etCommentInput.isFocusable = false
            etCommentInput.isFocusableInTouchMode = false
            etCommentInput.hint = "Đăng nhập để bình luận..."
            btnSendComment.alpha = 0.5f
        }
    }

    private fun startCommentPolling() {
        commentPollingJob?.cancel()
        commentPollingJob = lifecycleScope.launch {
            while (true) {
                kotlinx.coroutines.delay(5000L)
                if (::tabLayout.isInitialized && tabLayout.selectedTabPosition == 2) {
                    loadComments(currentEventId, silent = true)
                }
            }
        }
    }

    private fun setupCommentsView() {
        val layoutReplyBanner = findViewById<LinearLayout>(R.id.layoutReplyBanner)
        val tvReplyingTo = findViewById<TextView>(R.id.tvReplyingTo)
        val btnCancelReply = findViewById<TextView>(R.id.btnCancelReply)

        btnCancelReply?.setOnClickListener {
            replyingToComment = null
            layoutReplyBanner?.visibility = View.GONE
            etCommentInput.hint = if (isLoggedInUser()) "Viết bình luận của bạn..." else "Đăng nhập để bình luận..."
        }

        commentsAdapter = CommentsAdapter(
            currentUserId = sessionManager.getUserId(),
            onDeleteClick = { comment -> deleteComment(comment) },
            onEditClick = { comment -> editComment(comment) },
            onReplyClick = { comment ->
                if (!isLoggedInUser()) {
                    showLoginRequiredForComment()
                    return@CommentsAdapter
                }
                replyingToComment = comment
                val targetName = comment.tenHienThi ?: "người dùng"
                tvReplyingTo?.text = "Đang trả lời @$targetName"
                layoutReplyBanner?.visibility = View.VISIBLE
                etCommentInput.hint = "Viết câu trả lời cho $targetName..."
                etCommentInput.requestFocus()
            }
        )
        rvComments.adapter = commentsAdapter

        etCommentInput.setOnClickListener {
            if (!isLoggedInUser()) {
                showLoginRequiredForComment()
            }
        }
        updateCommentAuthUi()

        btnSendComment.setOnClickListener {
            postComment()
        }
    }

    private fun setupImageToggle() {
        ivHeroImage.setOnClickListener {
            if (!currentImageUrl.isNullOrBlank()) {
                isHeroExpanded90Percent = !isHeroExpanded90Percent
                val fromDp = if (isHeroExpanded90Percent) 360 else 580
                val toDp = if (isHeroExpanded90Percent) 580 else 360
                animateFrameHeroHeight(fromDp, toDp)
            }
        }
    }

    private fun animateFrameHeroHeight(from: Int, to: Int) {
        val density = resources.displayMetrics.density
        val fromPx = (from * density).toInt()
        val toPx = (to * density).toInt()

        val animator = ValueAnimator.ofInt(fromPx, toPx)
        animator.duration = 300
        animator.addUpdateListener { anim ->
            val valPx = anim.animatedValue as Int
            val params = frameHero.layoutParams
            params.height = valPx
            frameHero.layoutParams = params
        }
        animator.start()
    }

    private fun setupTabs() {
        tabLayout.addTab(tabLayout.newTab().setText("NỘI DUNG"))
        tabLayout.addTab(tabLayout.newTab().setText("TƯ LIỆU"))
        tabLayout.addTab(tabLayout.newTab().setText("BÌNH LUẬN"))

        tabLayout.addOnTabSelectedListener(object : TabLayout.OnTabSelectedListener {
            override fun onTabSelected(tab: TabLayout.Tab?) {
                when (tab?.position) {
                    0 -> {
                        commentPollingJob?.cancel()
                        layoutMainContent.visibility = View.VISIBLE
                        layoutMediaContainer.visibility = View.GONE
                        layoutCommentsContainer.visibility = View.GONE
                    }
                    1 -> {
                        commentPollingJob?.cancel()
                        layoutMainContent.visibility = View.GONE
                        layoutMediaContainer.visibility = View.VISIBLE
                        layoutCommentsContainer.visibility = View.GONE
                    }
                    2 -> {
                        layoutMainContent.visibility = View.GONE
                        layoutMediaContainer.visibility = View.GONE
                        layoutCommentsContainer.visibility = View.VISIBLE
                        loadComments(currentEventId)
                        startCommentPolling()
                    }
                }
            }
            override fun onTabUnselected(tab: TabLayout.Tab?) {}
            override fun onTabReselected(tab: TabLayout.Tab?) {}
        })
    }

    private fun loadEventDetail(eventId: Int) {
        progressBar.visibility = View.VISIBLE
        scrollViewContent.visibility = View.GONE

        lifecycleScope.launch {
            try {
                val detail = RetrofitClient.instance.getEventDetail(eventId)
                renderEventDetail(detail)
                progressBar.visibility = View.GONE
                scrollViewContent.visibility = View.VISIBLE
                checkAndRestoreReadingProgress(eventId)

                // Lưu nội dung chi tiết bài đọc này vào SQLite local để lần sau đọc offline có đầy đủ bài viết
                lifecycleScope.launch(Dispatchers.IO) {
                    try {
                        val dbHelper = OfflineDatabaseHelper(this@EventDetailActivity)
                        val offlineEv = OfflineEventDto(
                            id = detail.id,
                            idGiaiDoan = detail.giai_doan?.id,
                            tenSukien = detail.ten_sukien,
                            namDienRa = detail.nam_dien_ra,
                            thangDienRa = detail.thang_dien_ra,
                            ngayDienRa = detail.ngay_dien_ra,
                            noiDungTomTat = detail.noi_dung_tom_tat,
                            noiDungChiTiet = detail.noi_dung_chi_tiet_linked ?: detail.noi_dung_chi_tiet,
                            thumbnailUrl = detail.media?.firstOrNull()?.url_link
                        )
                        dbHelper.saveOfflinePack(OfflinePackResponse(events = listOf(offlineEv)))
                    } catch (e: Exception) {
                        Log.w("EventDetailActivity", "Error caching event detail to local DB", e)
                    }
                }
            } catch (e: Exception) {
                Log.e("EventDetailActivity", "Error loading event detail from API, trying offline DB", e)
                val offlineDetail = OfflineDatabaseHelper(this@EventDetailActivity).getOfflineEventDetail(eventId)
                if (offlineDetail != null) {
                    renderEventDetail(offlineDetail)
                    progressBar.visibility = View.GONE
                    scrollViewContent.visibility = View.VISIBLE
                    Toast.makeText(this@EventDetailActivity, "Đang xem dữ liệu Ngoại tuyến", Toast.LENGTH_SHORT).show()
                } else {
                    progressBar.visibility = View.GONE
                    Toast.makeText(this@EventDetailActivity, "Không thể tải dữ liệu sự kiện lúc này.", Toast.LENGTH_LONG).show()
                    finish()
                }
            }
        }
    }

    private fun renderEventDetail(detail: EventDetailResponse) {
        currentEventDetail = detail
        
        lifecycleScope.launch {
            val repository = BookmarkRepository(this@EventDetailActivity)
            isBookmarked = repository.isBookmarked(detail.id)
            btnBookmark.alpha = if (isBookmarked) 1.0f else 0.5f
        }

        val title = detail.ten_sukien ?: "CHI TIẾT SỰ KIỆN"
        tvStickyTitle.text = title
        tvEventTitle.text = title.uppercase()

        val year = detail.nam_dien_ra ?: 0
        val yearStr = DateFormatterUtils.formatYear(year)
        tvEventYear.text = "($yearStr)"

        tvDateBadge.text = "Mốc thời gian: ${DateFormatterUtils.formatDate(detail.ngay_dien_ra, detail.thang_dien_ra, detail.nam_dien_ra)}"

        renderEraContextBar(detail.giai_doan?.id, detail.giai_doan?.ten_giai_doan)
        renderCausalFlowRibbon(detail)

        val summaryText = detail.noi_dung_tom_tat ?: "Không có tóm tắt ngắn."
        findViewById<TextView>(R.id.tvQuickSummary)?.text = summaryText

        val rawHtmlText = detail.noi_dung_chi_tiet_linked ?: detail.noi_dung_chi_tiet ?: detail.noi_dung_tom_tat ?: "Không có nội dung chi tiết."
        
        val wordCount = rawHtmlText.split(Regex("\\s+")).filter { it.isNotBlank() }.size
        val minutes = maxOf(1, Math.round(wordCount / 200f))
        findViewById<TextView>(R.id.tvReadingTime)?.text = "~$minutes phút đọc"

        WikiLinkTextHelper.renderArticleAsAccordionSections(
            container = layoutArticleBlocks,
            rawText = rawHtmlText,
            onLinkClick = { linkedEventId, url ->
                if (linkedEventId != -1) {
                    val dialog = WikiPreviewBottomSheetDialog.newInstance(linkedEventId)
                    dialog.show(supportFragmentManager, "WikiPreviewDialog")
                } else {
                    val fullUrl = when {
                        url.startsWith("http://") || url.startsWith("https://") -> url
                        url.startsWith("event://") -> null
                        url.startsWith("/") -> "https://vi.wikipedia.org$url"
                        url.startsWith("wiki/") -> "https://vi.wikipedia.org/$url"
                        url.startsWith("figure://") || url.startsWith("nhanvat://") || url.startsWith("character://") || url.startsWith("person://") -> {
                            val name = url.substringAfter("://")
                            "https://vi.wikipedia.org/wiki/Special:Search?search=${Uri.encode(name)}"
                        }
                        else -> "https://vi.wikipedia.org/wiki/${Uri.encode(url)}"
                    }

                    if (!fullUrl.isNullOrBlank()) {
                        try {
                            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(fullUrl))
                            startActivity(intent)
                        } catch (e: Exception) {
                            Log.e("EventDetailActivity", "Error opening character link", e)
                            Toast.makeText(this, "Không thể mở liên kết lúc này.", Toast.LENGTH_SHORT).show()
                        }
                    } else {
                        Toast.makeText(this, "Liên kết: $url", Toast.LENGTH_SHORT).show()
                    }
                }
            },
            onImageClick = { imageUrl, caption ->
                val imageTitle = if (caption.isNotBlank()) caption else title
                val dialog = FullScreenImageDialog.newInstance(imageUrl, imageTitle)
                dialog.show(supportFragmentManager, "FullScreenImage")
            },
            textSizeSp = articleFontSizeSp
        )

        // Lọc phương tiện truyền thông (Hình ảnh & YouTube Video)
        val validMedia = detail.media?.filter {
            it.loai_media != "NO_VIDEO" && !it.url_link.isNullOrBlank() && it.url_link != "NONE"
        }.orEmpty()

        if (validMedia.isEmpty()) {
            tvNoMedia.visibility = View.VISIBLE
            eventMediaAdapter.submitList(emptyList())
        } else {
            tvNoMedia.visibility = View.GONE
            eventMediaAdapter.submitList(validMedia)
        }

        val imageMediaUrl = detail.media
            ?.firstOrNull {
                val url = it.url_link.orEmpty()
                url.startsWith("http") &&
                    (it.loai_media.equals("IMAGE", ignoreCase = true) ||
                        (!url.contains("youtube.com", true) && !url.contains("youtu.be", true)))
            }
            ?.url_link
        val inlineImageUrl = Regex("\\[\\[IMAGE:([^|\\]]+)")
            .find(detail.noi_dung_chi_tiet.orEmpty())
            ?.groupValues?.getOrNull(1)?.trim()
            ?.takeIf { it.startsWith("http") }
        val heroUrl = detail.thumbnail_url?.takeIf { it.startsWith("http") }
            ?: imageMediaUrl?.takeIf { it.isNotBlank() }
            ?: inlineImageUrl
        val density = resources.displayMetrics.density

        if (!heroUrl.isNullOrBlank()) {
            currentImageUrl = heroUrl
            ivHeroImage.alpha = 1.0f
            frameHero.layoutParams = frameHero.layoutParams.apply {
                height = (360 * density).toInt()
            }
            frameHero.requestLayout()
            Glide.with(this)
                .load(heroUrl)
                .centerCrop()
                .diskCacheStrategy(DiskCacheStrategy.ALL)
                .placeholder(R.drawable.trong_dong)
                .error(R.drawable.trong_dong)
                .into(ivHeroImage)
        } else {
            currentImageUrl = null
            ivHeroImage.setImageResource(R.drawable.trong_dong)
            ivHeroImage.alpha = 0.35f
            frameHero.layoutParams = frameHero.layoutParams.apply {
                height = (210 * density).toInt()
            }
            frameHero.requestLayout()
        }
    }

    private fun loadComments(eventId: Int, silent: Boolean = false) {
        if (!silent) {
            progressBarComments.visibility = View.VISIBLE
            tvNoComments.visibility = View.GONE
        }

        lifecycleScope.launch {
            try {
                val response = RetrofitClient.quizCommentApi.getEventComments(eventId = eventId, page = 1, limit = 30)
                if (!silent) progressBarComments.visibility = View.GONE
                if (response.comments.isEmpty()) {
                    tvNoComments.visibility = View.VISIBLE
                    commentsAdapter.submitList(emptyList())
                } else {
                    tvNoComments.visibility = View.GONE
                    commentsAdapter.submitThreadedComments(response.comments)
                }
            } catch (e: Exception) {
                if (!silent) {
                    progressBarComments.visibility = View.GONE
                    Log.e("EventDetailActivity", "Error loading comments", e)
                    Toast.makeText(this@EventDetailActivity, "Không thể tải bình luận lúc này.", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun postComment() {
        if (!isLoggedInUser()) {
            showLoginRequiredForComment()
            return
        }

        val content = etCommentInput.text.toString().trim()
        if (content.isEmpty()) {
            Toast.makeText(this, "Vui lòng nhập nội dung bình luận!", Toast.LENGTH_SHORT).show()
            return
        }

        val userId = sessionManager.getUserId() ?: return
        val username = sessionManager.getUsername() ?: "Người dùng"
        val replyTarget = replyingToComment

        progressBarComments.visibility = View.VISIBLE
        lifecycleScope.launch {
            try {
                if (replyTarget != null) {
                    val replyReq = com.example.vietnamhistoryapp.data.model.CommentReplyRequest(
                        idUser = userId,
                        tenHienThi = username,
                        noiDung = content
                    )
                    RetrofitClient.quizCommentApi.replyComment(replyTarget.id, replyReq)
                    replyingToComment = null
                    findViewById<LinearLayout>(R.id.layoutReplyBanner)?.visibility = View.GONE
                    etCommentInput.hint = "Viết bình luận của bạn..."
                    Toast.makeText(this@EventDetailActivity, "Đã gửi trả lời!", Toast.LENGTH_SHORT).show()
                } else {
                    val request = CommentCreateRequest(
                        idSukien = currentEventId,
                        idUser = userId,
                        tenHienThi = username,
                        noiDung = content
                    )
                    RetrofitClient.quizCommentApi.postComment(request)
                    Toast.makeText(this@EventDetailActivity, "Đã gửi bình luận!", Toast.LENGTH_SHORT).show()
                }
                etCommentInput.text.clear()
                loadComments(currentEventId)
            } catch (e: Exception) {
                progressBarComments.visibility = View.GONE
                Log.e("EventDetailActivity", "Error posting comment", e)
                Toast.makeText(this@EventDetailActivity, "Không thể gửi bình luận lúc này.", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun deleteComment(comment: CommentDto) {
        val userId = sessionManager.getUserId() ?: return
        progressBarComments.visibility = View.VISIBLE
        lifecycleScope.launch {
            try {
                RetrofitClient.quizCommentApi.deleteComment(comment.id, userId)
                Toast.makeText(this@EventDetailActivity, "Đã xóa bình luận thành công!", Toast.LENGTH_SHORT).show()
                loadComments(currentEventId)
            } catch (e: Exception) {
                progressBarComments.visibility = View.GONE
                Log.e("EventDetailActivity", "Error deleting comment", e)
                Toast.makeText(this@EventDetailActivity, "Không thể xóa bình luận lúc này.", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun editComment(comment: CommentDto) {
        val userId = sessionManager.getUserId() ?: return
        val builder = androidx.appcompat.app.AlertDialog.Builder(this)
        builder.setTitle("Sửa bình luận")

        val input = EditText(this)
        input.setText(comment.noiDung)
        input.setSelection(comment.noiDung.length)
        builder.setView(input)

        builder.setPositiveButton("Lưu") { _, _ ->
            val newContent = input.text.toString().trim()
            if (newContent.isNotEmpty()) {
                progressBarComments.visibility = View.VISIBLE
                lifecycleScope.launch {
                    try {
                        val request = CommentUpdateRequest(idUser = userId, noiDung = newContent)
                        RetrofitClient.quizCommentApi.updateComment(comment.id, request)
                        Toast.makeText(this@EventDetailActivity, "Đã cập nhật bình luận!", Toast.LENGTH_SHORT).show()
                        loadComments(currentEventId)
                    } catch (e: Exception) {
                        progressBarComments.visibility = View.GONE
                        Log.e("EventDetailActivity", "Error updating comment", e)
                        Toast.makeText(this@EventDetailActivity, "Không thể sửa bình luận lúc này.", Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }
        builder.setNegativeButton("Hủy", null)
        builder.show()
    }

    private fun renderEraContextBar(currentEraId: Int?, currentEraName: String?) {
        val tvCurrentEra = findViewById<TextView>(R.id.tvCurrentEra) ?: return

        tvCurrentEra.text = currentEraName ?: "Thời kỳ lịch sử"
        if (currentEraId == null) return

        lifecycleScope.launch {
            try {
                val contextResp = RetrofitClient.homeContextApi.getEraContext(currentEraId)
                contextResp.currentEra?.tenGiaiDoan?.let { tvCurrentEra.text = it }
            } catch (e: Exception) {
                Log.w("EventDetailActivity", "Online era context failed, using era name fallback", e)
            }
        }
    }

    private fun renderCausalFlowRibbon(detail: EventDetailResponse) {
        val container = findViewById<LinearLayout>(R.id.containerCausalFlowRibbon) ?: return
        container.removeAllViews()

        lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(this@EventDetailActivity)
            val allItems = dbHelper.getAllOfflineStreamItems()
            val currentYear = detail.nam_dien_ra ?: 0
            val currentId = detail.id

            val preItems = mutableListOf<Pair<String, StreamEventItem>>()
            val postItems = mutableListOf<Pair<String, StreamEventItem>>()

            val directLinks = detail.lien_ket_su_kien
            if (directLinks != null) {
                directLinks.tienDe?.forEach { link ->
                    val item = StreamEventItem(
                        id = link.id,
                        id_giai_doan = null,
                        ten_giai_doan = null,
                        ten_sukien = link.ten_sukien,
                        nam_dien_ra = link.nam_dien_ra,
                        thang_dien_ra = null,
                        ngay_dien_ra = null,
                        noi_dung_tom_tat = null,
                        thumbnail_url = null
                    )
                    preItems.add(Pair("← Tiền đề", item))
                }
                directLinks.ketQua?.forEach { link ->
                    val item = StreamEventItem(
                        id = link.id,
                        id_giai_doan = null,
                        ten_giai_doan = null,
                        ten_sukien = link.ten_sukien,
                        nam_dien_ra = link.nam_dien_ra,
                        thang_dien_ra = null,
                        ngay_dien_ra = null,
                        noi_dung_tom_tat = null,
                        thumbnail_url = null
                    )
                    postItems.add(Pair("Hệ quả →", item))
                }
            }

            if (preItems.isEmpty()) {
                val neighborsBefore = allItems
                    .filter { (it.nam_dien_ra ?: 0) < currentYear || ((it.nam_dien_ra ?: 0) == currentYear && it.id < currentId) }
                    .sortedWith(compareBy({ it.nam_dien_ra ?: 0 }, { it.id }))
                    .takeLast(2)

                for (item in neighborsBefore) {
                    preItems.add(Pair("← Tiền đề", item))
                }
            }

            if (postItems.isEmpty()) {
                val neighborsAfter = allItems
                    .filter { (it.nam_dien_ra ?: 0) > currentYear || ((it.nam_dien_ra ?: 0) == currentYear && it.id > currentId) }
                    .sortedWith(compareBy({ it.nam_dien_ra ?: 0 }, { it.id }))
                    .take(2)

                for (item in neighborsAfter) {
                    postItems.add(Pair("Hệ quả →", item))
                }
            }

            val flowItems = preItems.takeLast(2) + postItems.take(2)

            withContext(Dispatchers.Main) {
                if (!isAddedActivity()) return@withContext
                if (flowItems.isEmpty()) {
                    findViewById<View>(R.id.layoutCausalFlowContainer)?.visibility = View.GONE
                    return@withContext
                }

                findViewById<View>(R.id.layoutCausalFlowContainer)?.visibility = View.VISIBLE
                val density = resources.displayMetrics.density

                for ((badgeLabel, item) in flowItems) {
                    val card = MaterialCardView(this@EventDetailActivity).apply {
                        layoutParams = LinearLayout.LayoutParams(
                            (190 * density).toInt(),
                            LinearLayout.LayoutParams.WRAP_CONTENT
                        ).apply {
                            setMargins(0, 0, (10 * density).toInt(), 0)
                        }
                        setCardBackgroundColor(ContextCompat.getColor(this@EventDetailActivity, R.color.app_card))
                        strokeColor = ContextCompat.getColor(this@EventDetailActivity, R.color.app_accent)
                        strokeWidth = (1 * density).toInt()
                        radius = 12 * density
                        isClickable = true
                        isFocusable = true

                        val layout = LinearLayout(this@EventDetailActivity).apply {
                            layoutParams = LinearLayout.LayoutParams(
                                LinearLayout.LayoutParams.MATCH_PARENT,
                                LinearLayout.LayoutParams.WRAP_CONTENT
                            )
                            orientation = LinearLayout.VERTICAL
                            val p = (10 * density).toInt()
                            setPadding(p, p, p, p)

                            val tvBadge = TextView(this@EventDetailActivity).apply {
                                layoutParams = LinearLayout.LayoutParams(
                                    LinearLayout.LayoutParams.WRAP_CONTENT,
                                    LinearLayout.LayoutParams.WRAP_CONTENT
                                )
                                text = badgeLabel
                                setTextColor(Color.parseColor("#D4AF37"))
                                textSize = 10f
                                setTypeface(null, Typeface.BOLD)
                            }

                            val tvTitle = TextView(this@EventDetailActivity).apply {
                                layoutParams = LinearLayout.LayoutParams(
                                    LinearLayout.LayoutParams.MATCH_PARENT,
                                    LinearLayout.LayoutParams.WRAP_CONTENT
                                ).apply {
                                    topMargin = (4 * density).toInt()
                                }
                                text = item.ten_sukien ?: "Sự kiện"
                                setTextColor(ContextCompat.getColor(this@EventDetailActivity, R.color.app_text_primary))
                                textSize = 13f
                                setTypeface(Typeface.SERIF, Typeface.BOLD)
                                maxLines = 2
                                ellipsize = android.text.TextUtils.TruncateAt.END
                            }

                            val yearStr = DateFormatterUtils.formatYear(item.nam_dien_ra ?: 0)
                            val tvYear = TextView(this@EventDetailActivity).apply {
                                layoutParams = LinearLayout.LayoutParams(
                                    LinearLayout.LayoutParams.WRAP_CONTENT,
                                    LinearLayout.LayoutParams.WRAP_CONTENT
                                ).apply {
                                    topMargin = (4 * density).toInt()
                                }
                                text = "Năm $yearStr"
                                setTextColor(ContextCompat.getColor(this@EventDetailActivity, R.color.app_text_secondary))
                                textSize = 11f
                            }

                            addView(tvBadge)
                            addView(tvTitle)
                            addView(tvYear)
                        }
                        addView(layout)

                        setOnClickListener {
                            val intent = Intent(this@EventDetailActivity, EventDetailActivity::class.java).apply {
                                putExtra("EXTRA_EVENT_ID", item.id)
                            }
                            startActivity(intent)
                        }
                    }

                    container.addView(card)
                }
            }
        }
    }

    private fun isAddedActivity(): Boolean {
        return !isFinishing && !isDestroyed
    }
}
