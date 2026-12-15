package com.example.vietnamhistoryapp.ui

import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.os.Bundle
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.model.RecentReadingItemDto
import com.example.vietnamhistoryapp.data.pref.SessionManager
import com.example.vietnamhistoryapp.data.pref.ThemeManager
import com.example.vietnamhistoryapp.utils.DateFormatterUtils
import com.example.vietnamhistoryapp.views.LoginActivity
import com.google.android.material.bottomnavigation.BottomNavigationView
import com.google.android.material.card.MaterialCardView
import com.google.android.material.switchmaterial.SwitchMaterial
import kotlinx.coroutines.launch

class ProfileFragment : Fragment() {

    private lateinit var tvProfileName: TextView
    private lateinit var tvProfileEmail: TextView
    private lateinit var tvProfileRole: TextView
    private lateinit var btnLoginNow: Button
    private lateinit var btnLogout: Button
    private lateinit var switchDarkMode: SwitchMaterial

    private lateinit var tvStatEventsRead: TextView
    private lateinit var tvStatCompletion: TextView
    private lateinit var tvStatQuizCount: TextView
    private lateinit var tvStatQuizBest: TextView

    private lateinit var tvNoHistory: TextView
    private lateinit var containerRecentHistory: LinearLayout

    private lateinit var sessionManager: SessionManager

    override fun onCreateView(
        inflater: LayoutInflater, container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        return inflater.inflate(R.layout.fragment_profile, container, false)
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        sessionManager = SessionManager(requireContext())

        initViews(view)
        setupListeners()
    }

    override fun onResume() {
        super.onResume()
        loadUserProfileData()
    }

    override fun onHiddenChanged(hidden: Boolean) {
        super.onHiddenChanged(hidden)
        if (!hidden && isAdded) {
            loadUserProfileData()
        }
    }

    private fun initViews(view: View) {
        switchDarkMode = view.findViewById(R.id.switchDarkMode)
        switchDarkMode.isSaveEnabled = false
        tvProfileName = view.findViewById(R.id.tvProfileName)
        tvProfileEmail = view.findViewById(R.id.tvProfileEmail)
        tvProfileRole = view.findViewById(R.id.tvProfileRole)
        btnLoginNow = view.findViewById(R.id.btnLoginNow)
        btnLogout = view.findViewById(R.id.btnLogout)

        tvStatEventsRead = view.findViewById(R.id.tvStatEventsRead)
        tvStatCompletion = view.findViewById(R.id.tvStatCompletion)
        tvStatQuizCount = view.findViewById(R.id.tvStatQuizCount)
        tvStatQuizBest = view.findViewById(R.id.tvStatQuizBest)

        tvNoHistory = view.findViewById(R.id.tvNoHistory)
        containerRecentHistory = view.findViewById(R.id.containerRecentHistory)
    }

    private fun setupListeners() {
        view?.findViewById<ImageView>(R.id.btnBack)?.setOnClickListener {
            requireActivity().findViewById<BottomNavigationView>(R.id.bottom_nav)?.selectedItemId = R.id.nav_home
        }

        switchDarkMode.setOnCheckedChangeListener { buttonView, isChecked ->
            if (buttonView.isPressed && isChecked != ThemeManager.isDarkMode(requireContext())) {
                ThemeManager.setDarkMode(requireContext(), isChecked)
            }
        }

        btnLogout.setOnClickListener {
            androidx.appcompat.app.AlertDialog.Builder(requireContext())
                .setTitle("Đăng xuất")
                .setMessage("Bạn có chắc chắn muốn đăng xuất khỏi tài khoản hiện tại?")
                .setPositiveButton("Đăng xuất") { _, _ ->
                    lifecycleScope.launch {
                        try {
                            RetrofitClient.authApi.logout()
                        } catch (e: Exception) {
                            Log.w("ProfileFragment", "Server logout error (will clear local session)", e)
                        } finally {
                            sessionManager.clearSession()
                            val intent = Intent(requireContext(), LoginActivity::class.java).apply {
                                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
                            }
                            startActivity(intent)
                        }
                    }
                }
                .setNegativeButton("Hủy", null)
                .show()
        }

        btnLoginNow.setOnClickListener {
            val intent = Intent(requireContext(), LoginActivity::class.java)
            startActivity(intent)
        }
    }

    private fun loadUserProfileData() {
        switchDarkMode.isChecked = ThemeManager.isDarkMode(requireContext())

        val userId = sessionManager.getUserId()
        val username = sessionManager.getUsername()
        val email = sessionManager.getEmail()
        val hoTen = sessionManager.getHoTen()

        val isLoggedIn = !userId.isNullOrEmpty() && userId != "GUEST"

        if (isLoggedIn) {
            tvProfileName.text = hoTen ?: username ?: "Người dùng"
            tvProfileEmail.text = email ?: ""
            tvProfileEmail.visibility = View.VISIBLE
            tvProfileRole.text = "Thành viên"
            btnLoginNow.visibility = View.GONE
            btnLogout.visibility = View.VISIBLE
        } else {
            tvProfileName.text = "Khách (Chưa đăng nhập)"
            tvProfileEmail.text = "Đăng nhập để lưu tiến trình học tập"
            tvProfileEmail.visibility = View.VISIBLE
            tvProfileRole.text = "Khách"
            btnLoginNow.visibility = View.VISIBLE
            btnLogout.visibility = View.GONE
        }

        // Nếu là User thật, gọi API lấy thống kê tiến trình đọc & quiz
        if (isLoggedIn) {
            loadOnlineStatsAndHistory(userId!!)
        } else {
            // Mặc định cho Khách
            tvStatEventsRead.text = "0/0"
            tvStatCompletion.text = "0%"
            tvStatQuizCount.text = "0"
            tvStatQuizBest.text = "0%"
            tvNoHistory.visibility = View.VISIBLE
            containerRecentHistory.removeAllViews()
        }
    }

    private fun loadOnlineStatsAndHistory(userId: String) {
        // 1. Báo cáo đọc & lịch sử đọc
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val summary = RetrofitClient.readingProgressApi.getUserReadingSummary(userId)
                if (!isAdded) return@launch

                tvStatEventsRead.text = "${summary.completedEvents}/${summary.totalSystemEvents}"
                tvStatCompletion.text = "${summary.completionPercentage.toInt()}%"

                containerRecentHistory.removeAllViews()
                if (summary.recentHistory.isEmpty()) {
                    tvNoHistory.visibility = View.VISIBLE
                } else {
                    tvNoHistory.visibility = View.GONE
                    for (item in summary.recentHistory) {
                        containerRecentHistory.addView(createRecentHistoryCard(item))
                    }
                }
            } catch (e: Exception) {
                Log.w("ProfileFragment", "Could not load reading summary", e)
            }
        }

        // 2. Thống kê Quiz
        viewLifecycleOwner.lifecycleScope.launch {
            try {
                val quizSummary = RetrofitClient.quizCommentApi.getUserQuizSummary(userId)
                if (!isAdded) return@launch

                tvStatQuizCount.text = "${quizSummary.totalAttempts}"
                tvStatQuizBest.text = "${quizSummary.bestPercentage.toInt()}%"
            } catch (e: Exception) {
                Log.w("ProfileFragment", "Could not load quiz summary", e)
            }
        }
    }

    private fun createRecentHistoryCard(item: RecentReadingItemDto): View {
        val cardView = MaterialCardView(requireContext()).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                val density = resources.displayMetrics.density
                setMargins(0, 0, 0, (8 * density).toInt())
            }
            setCardBackgroundColor(ContextCompat.getColor(requireContext(), R.color.app_card))
            strokeColor = ContextCompat.getColor(requireContext(), R.color.app_stroke)
            strokeWidth = (1 * resources.displayMetrics.density).toInt()
            radius = 12 * resources.displayMetrics.density
            isClickable = true
            isFocusable = true

            val layout = LinearLayout(requireContext()).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
                orientation = LinearLayout.VERTICAL
                val paddingPx = (12 * resources.displayMetrics.density).toInt()
                setPadding(paddingPx, paddingPx, paddingPx, paddingPx)

                val tvTitle = TextView(requireContext()).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    )
                    text = item.tenSukien
                    setTextColor(ContextCompat.getColor(requireContext(), R.color.app_text_primary))
                    textSize = 14f
                    setTypeface(null, Typeface.BOLD)
                }

                val displayPercent = if (item.daHoanThanh) 100 else item.phanTramHoanThanh.toInt().coerceIn(0, 100)

                val tvProgress = TextView(requireContext()).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.WRAP_CONTENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply {
                        topMargin = (4 * resources.displayMetrics.density).toInt()
                    }
                    val statusStr = if (item.daHoanThanh) " (Đã hoàn thành)" else ""
                    text = "Đã đọc ${displayPercent}%$statusStr"
                    setTextColor(ContextCompat.getColor(requireContext(), R.color.app_text_secondary))
                    textSize = 12f
                }

                val pb = ProgressBar(
                    requireContext(),
                    null,
                    android.R.attr.progressBarStyleHorizontal
                ).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        (6 * resources.displayMetrics.density).toInt()
                    ).apply {
                        topMargin = (6 * resources.displayMetrics.density).toInt()
                    }
                    max = 100
                    progress = displayPercent
                    progressTintList = android.content.res.ColorStateList.valueOf(Color.parseColor("#D4AF37"))
                }

                addView(tvTitle)
                addView(tvProgress)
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
}
