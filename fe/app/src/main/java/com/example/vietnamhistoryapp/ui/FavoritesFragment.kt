package com.example.vietnamhistoryapp.ui

import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.pref.BookmarkItem
import com.example.vietnamhistoryapp.data.repository.BookmarkRepository
import com.example.vietnamhistoryapp.utils.DateFormatterUtils
import com.example.vietnamhistoryapp.utils.MotionUtils.applyPressBounce
import com.google.android.material.card.MaterialCardView
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class FavoritesFragment : Fragment() {

    private lateinit var etSearchFavorites: EditText
    private lateinit var btnClearFavoritesSearch: ImageView
    private lateinit var tvFavoritesEmpty: TextView
    private lateinit var containerFavorites: LinearLayout

    private var searchJob: Job? = null
    private var loadJob: Job? = null

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        return inflater.inflate(R.layout.fragment_favorites, container, false)
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        etSearchFavorites = view.findViewById(R.id.etSearchFavorites)
        btnClearFavoritesSearch = view.findViewById(R.id.btnClearFavoritesSearch)
        tvFavoritesEmpty = view.findViewById(R.id.tvFavoritesEmpty)
        containerFavorites = view.findViewById(R.id.containerFavorites)

        btnClearFavoritesSearch.setOnClickListener {
            etSearchFavorites.text?.clear()
        }

        etSearchFavorites.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                val query = s?.toString().orEmpty()
                btnClearFavoritesSearch.visibility = if (query.isNotEmpty()) View.VISIBLE else View.GONE
                searchJob?.cancel()
                searchJob = viewLifecycleOwner.lifecycleScope.launch {
                    delay(300)
                    renderFavorites(query)
                }
            }
            override fun afterTextChanged(s: Editable?) = Unit
        })
    }

    override fun onResume() {
        super.onResume()
        renderFavorites()
    }

    override fun onHiddenChanged(hidden: Boolean) {
        super.onHiddenChanged(hidden)
        if (!hidden && isAdded) {
            renderFavorites()
        }
    }

    private fun renderFavorites(
        query: String? = if (::etSearchFavorites.isInitialized) etSearchFavorites.text?.toString() else null
    ) {
        val cleanQuery = query?.trim()?.takeIf { it.isNotEmpty() }
        loadJob?.cancel()
        containerFavorites.removeAllViews()
        loadJob = viewLifecycleOwner.lifecycleScope.launch {
            val repository = BookmarkRepository(requireContext())
            val bookmarks = repository.getBookmarks(cleanQuery)
            if (!isAdded) return@launch

            if (bookmarks.isEmpty()) {
                tvFavoritesEmpty.text = if (cleanQuery != null) {
                    "Không tìm thấy sự kiện đã lưu phù hợp với \"$cleanQuery\"."
                } else {
                    "Chưa có sự kiện nào được lưu vào danh sách yêu thích."
                }
                tvFavoritesEmpty.visibility = View.VISIBLE
            } else {
                tvFavoritesEmpty.visibility = View.GONE
                for (bm in bookmarks) {
                    containerFavorites.addView(createFavoriteCard(bm))
                }
            }
        }
    }

    @Suppress("DEPRECATION")
    private fun createFavoriteCard(item: BookmarkItem): View {
        val density = resources.displayMetrics.density
        val cardView = MaterialCardView(requireContext()).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                setMargins(0, 0, 0, (10 * density).toInt())
            }
            setCardBackgroundColor(ContextCompat.getColor(requireContext(), R.color.app_card))
            strokeColor = ContextCompat.getColor(requireContext(), R.color.app_stroke)
            strokeWidth = (1 * density).toInt()
            radius = 14 * density
            cardElevation = 0f
            isClickable = true
            isFocusable = true
            applyPressBounce(0.98f)

            val contentLayout = LinearLayout(requireContext()).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
                orientation = LinearLayout.VERTICAL
                val padH = (16 * density).toInt()
                val padV = (14 * density).toInt()
                setPadding(padH, padV, padH, padV)
            }

            if (item.namDienRa != null || !item.tenGiaiDoan.isNullOrBlank()) {
                val metaRow = LinearLayout(requireContext()).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    )
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }

                if (item.namDienRa != null) {
                    val tvYear = TextView(requireContext()).apply {
                        layoutParams = LinearLayout.LayoutParams(
                            0,
                            LinearLayout.LayoutParams.WRAP_CONTENT,
                            1f
                        )
                        text = DateFormatterUtils.formatYear(item.namDienRa)
                        setTextColor(ContextCompat.getColor(requireContext(), R.color.app_accent))
                        textSize = 12f
                        setTypeface(null, Typeface.BOLD)
                    }
                    metaRow.addView(tvYear)
                }

                if (!item.tenGiaiDoan.isNullOrBlank()) {
                    val accentColor = ContextCompat.getColor(requireContext(), R.color.app_accent)
                    val badgeBg = GradientDrawable().apply {
                        cornerRadius = 999f
                        setColor(Color.argb(32, Color.red(accentColor), Color.green(accentColor), Color.blue(accentColor)))
                        setStroke((1 * density).toInt(), Color.argb(90, Color.red(accentColor), Color.green(accentColor), Color.blue(accentColor)))
                    }
                    val tvEra = TextView(requireContext()).apply {
                        text = item.tenGiaiDoan
                        setTextColor(accentColor)
                        textSize = 11f
                        setTypeface(null, Typeface.BOLD)
                        background = badgeBg
                        setPadding((10 * density).toInt(), (3 * density).toInt(), (10 * density).toInt(), (3 * density).toInt())
                        maxLines = 1
                    }
                    metaRow.addView(tvEra)
                }

                contentLayout.addView(metaRow)
            }

            val tvTitle = TextView(requireContext()).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply {
                    if (item.namDienRa != null || !item.tenGiaiDoan.isNullOrBlank()) {
                        topMargin = (6 * density).toInt()
                    }
                }
                text = item.tenSukien
                setTextColor(ContextCompat.getColor(requireContext(), R.color.app_text_primary))
                textSize = 15f
                setTypeface(null, Typeface.BOLD)
            }
            contentLayout.addView(tvTitle)
            addView(contentLayout)

            setOnClickListener {
                val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                    putExtra("EXTRA_EVENT_ID", item.id)
                }
                startActivity(intent)
                requireActivity().overridePendingTransition(R.anim.slide_in_right, R.anim.fade_out_fast)
            }
        }
        return cardView
    }
}
