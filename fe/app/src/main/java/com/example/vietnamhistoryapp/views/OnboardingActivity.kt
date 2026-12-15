package com.example.vietnamhistoryapp.views

import android.animation.ObjectAnimator
import android.animation.ValueAnimator
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.animation.AccelerateDecelerateInterpolator
import android.view.animation.LinearInterpolator
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.widget.AppCompatButton
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.recyclerview.widget.RecyclerView
import androidx.viewpager2.widget.ViewPager2
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.pref.ThemeManager
import kotlin.math.abs

class OnboardingActivity : AppCompatActivity() {

    companion object {
        const val PREF_ONBOARDING = "APP_ONBOARDING_PREFS"
        const val KEY_IS_FIRST_LAUNCH = "IS_FIRST_LAUNCH"
    }

    data class OnboardingSlide(
        val tag: String,
        val title: String,
        val desc: String,
        val imageRes: Int,
        val isLogoFull: Boolean = false
    )

    private lateinit var ivTrongDong: ImageView
    private lateinit var vpOnboarding: ViewPager2
    private lateinit var layoutDots: LinearLayout
    private lateinit var btnSkip: TextView
    private lateinit var btnNext: AppCompatButton

    private var rotateAnimator: ObjectAnimator? = null
    private val itemAnimators = mutableListOf<ObjectAnimator>()

    private val slides = listOf(
        OnboardingSlide(
            tag = "BIÊN NIÊN SỬ VIỆT NAM",
            title = "Hào Khí Ngàn Năm",
            desc = "Khám phá dòng chảy 24 thời kỳ và gần 1.000 dấu mốc dựng nước, giữ nước hào hùng của dân tộc.",
            imageRes = R.drawable.con_hac
        ),
        OnboardingSlide(
            tag = "ĐỌC SÂU • HIỂU RỘNG",
            title = "Liên Kết Tiền Đề & Hệ Quả",
            desc = "Theo dõi mạch nhân quả lịch sử, xem tư liệu ảnh, video trực quan và thảo luận cùng cộng đồng.",
            imageRes = R.drawable.ic_launcher_full,
            isLogoFull = true
        ),
        OnboardingSlide(
            tag = "ÔN TẬP • HỌC MỌI LÚC",
            title = "Trắc Nghiệm & Ngoại Tuyến",
            desc = "Luyện tập câu hỏi theo từng thời kỳ, tự động lưu tiến độ và đọc mượt mà ngay cả khi không có mạng.",
            imageRes = R.drawable.compass
        )
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        ThemeManager.applySavedTheme(this)
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContentView(R.layout.activity_onboarding)

        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.onboardingRoot)) { v, insets ->
            val systemBars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            v.setPadding(systemBars.left, systemBars.top, systemBars.right, systemBars.bottom)
            insets
        }

        ivTrongDong = findViewById(R.id.ivOnboardingTrongDong)
        vpOnboarding = findViewById(R.id.vpOnboarding)
        layoutDots = findViewById(R.id.layoutDots)
        btnSkip = findViewById(R.id.btnSkipOnboarding)
        btnNext = findViewById(R.id.btnNextOnboarding)

        startBackgroundRotation()
        setupViewPager()
        setupDots(0)

        btnSkip.setOnClickListener { completeOnboarding() }
        btnNext.setOnClickListener {
            val next = vpOnboarding.currentItem + 1
            if (next < slides.size) {
                vpOnboarding.setCurrentItem(next, true)
            } else {
                completeOnboarding()
            }
        }
    }

    private fun startBackgroundRotation() {
        rotateAnimator = ObjectAnimator.ofFloat(ivTrongDong, View.ROTATION, 0f, 360f).apply {
            duration = 35000L
            repeatCount = ValueAnimator.INFINITE
            interpolator = LinearInterpolator()
            start()
        }
    }

    private fun setupViewPager() {
        vpOnboarding.adapter = OnboardingAdapter(slides, itemAnimators)
        vpOnboarding.setPageTransformer { page, position ->
            val cardVisual = page.findViewById<View>(R.id.cardOnboardVisual)
            val textGroup = page.findViewById<View>(R.id.layoutOnboardText)
            val absPos = abs(position)

            cardVisual?.apply {
                translationX = -position * page.width * 0.35f
                scaleX = (1f - absPos * 0.14f).coerceAtLeast(0.85f)
                scaleY = (1f - absPos * 0.14f).coerceAtLeast(0.85f)
                alpha = (1f - absPos * 0.6f).coerceIn(0.2f, 1f)
            }
            textGroup?.apply {
                translationX = position * page.width * 0.15f
                alpha = (1f - absPos * 1.1f).coerceIn(0f, 1f)
            }
        }

        vpOnboarding.registerOnPageChangeCallback(object : ViewPager2.OnPageChangeCallback() {
            override fun onPageSelected(position: Int) {
                super.onPageSelected(position)
                setupDots(position)
                if (position == slides.lastIndex) {
                    btnNext.text = "BẮT ĐẦU HÀNH TRÌNH ➔"
                    btnSkip.visibility = View.INVISIBLE
                } else {
                    btnNext.text = "Tiếp tục"
                    btnSkip.visibility = View.VISIBLE
                }
            }
        })
    }

    private fun setupDots(activeIndex: Int) {
        layoutDots.removeAllViews()
        val density = resources.displayMetrics.density
        val accent = ContextCompat.getColor(this, R.color.app_accent)
        val inactive = ContextCompat.getColor(this, R.color.app_stroke)

        for (i in slides.indices) {
            val dot = View(this)
            val isSelected = (i == activeIndex)
            val widthPx = ((if (isSelected) 24 else 8) * density).toInt()
            val heightPx = (8 * density).toInt()
            dot.layoutParams = LinearLayout.LayoutParams(widthPx, heightPx).apply {
                marginStart = (4 * density).toInt()
                marginEnd = (4 * density).toInt()
            }
            dot.background = GradientDrawable().apply {
                cornerRadius = 999f
                setColor(if (isSelected) accent else inactive)
            }
            layoutDots.addView(dot)
        }
    }

    private fun completeOnboarding() {
        getSharedPreferences(PREF_ONBOARDING, MODE_PRIVATE).edit()
            .putBoolean(KEY_IS_FIRST_LAUNCH, false)
            .apply()

        startActivity(Intent(this, LoginActivity::class.java))
        @Suppress("DEPRECATION")
        overridePendingTransition(R.anim.fade_in_fast, R.anim.fade_out_fast)
        finish()
    }

    override fun onDestroy() {
        rotateAnimator?.cancel()
        rotateAnimator = null
        itemAnimators.forEach { it.cancel() }
        itemAnimators.clear()
        super.onDestroy()
    }

    private class OnboardingAdapter(
        private val items: List<OnboardingSlide>,
        private val animators: MutableList<ObjectAnimator>
    ) : RecyclerView.Adapter<OnboardingAdapter.ViewHolder>() {

        class ViewHolder(view: View) : RecyclerView.ViewHolder(view) {
            val cardVisual: View = view.findViewById(R.id.cardOnboardVisual)
            val ivIllustration: ImageView = view.findViewById(R.id.ivOnboardIllustration)
            val tvTag: TextView = view.findViewById(R.id.tvOnboardTag)
            val tvTitle: TextView = view.findViewById(R.id.tvOnboardTitle)
            val tvDesc: TextView = view.findViewById(R.id.tvOnboardDesc)
        }

        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
            val v = LayoutInflater.from(parent.context).inflate(R.layout.item_onboarding_page, parent, false)
            return ViewHolder(v)
        }

        override fun onBindViewHolder(holder: ViewHolder, position: Int) {
            val slide = items[position]
            val ctx = holder.itemView.context
            val density = ctx.resources.displayMetrics.density

            holder.tvTag.text = slide.tag
            holder.tvTitle.text = slide.title
            holder.tvDesc.text = slide.desc
            holder.ivIllustration.setImageResource(slide.imageRes)

            if (slide.isLogoFull) {
                holder.ivIllustration.setPadding(0, 0, 0, 0)
                holder.ivIllustration.scaleType = ImageView.ScaleType.CENTER_CROP
                holder.ivIllustration.clearColorFilter()
            } else {
                val pad = (28 * density).toInt()
                holder.ivIllustration.setPadding(pad, pad, pad, pad)
                holder.ivIllustration.scaleType = ImageView.ScaleType.FIT_CENTER
                if (slide.imageRes == R.drawable.compass) {
                    holder.ivIllustration.setColorFilter(ContextCompat.getColor(ctx, R.color.app_accent))
                } else {
                    holder.ivIllustration.clearColorFilter()
                }
            }

            // Hoạt ảnh nổi/lắc nhẹ cho biểu tượng từng slide
            val anim = when (position) {
                0 -> ObjectAnimator.ofFloat(holder.cardVisual, View.TRANSLATION_Y, -6f * density, 6f * density).apply {
                    duration = 2200L
                }
                2 -> ObjectAnimator.ofFloat(holder.ivIllustration, View.ROTATION, -8f, 8f).apply {
                    duration = 2000L
                }
                else -> ObjectAnimator.ofFloat(holder.cardVisual, View.SCALE_X, 0.97f, 1.03f).apply {
                    duration = 2400L
                }
            }.apply {
                repeatMode = ValueAnimator.REVERSE
                repeatCount = ValueAnimator.INFINITE
                interpolator = AccelerateDecelerateInterpolator()
                start()
            }
            animators.add(anim)
        }

        override fun getItemCount(): Int = items.size
    }
}
