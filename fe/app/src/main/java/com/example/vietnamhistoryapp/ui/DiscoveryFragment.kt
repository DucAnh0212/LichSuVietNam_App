package com.example.vietnamhistoryapp.ui

import android.content.Intent
import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.util.Log
import android.view.HapticFeedbackConstants
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.local.OfflineDatabaseHelper
import com.example.vietnamhistoryapp.data.model.OfflineEventDto
import com.example.vietnamhistoryapp.data.model.OfflinePackResponse
import com.example.vietnamhistoryapp.data.model.StreamEventItem
import com.example.vietnamhistoryapp.ui.discovery.accordion.AccordionTimelineAdapter
import com.example.vietnamhistoryapp.ui.discovery.accordion.TimelineNode
import com.example.vietnamhistoryapp.ui.discovery.accordion.TimelineTreeManager
import com.google.android.material.bottomnavigation.BottomNavigationView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

class DiscoveryFragment : Fragment() {

    companion object {
        var pendingCategoryPreset: String? = null // null = Tất cả, "CHARACTER" = Nhân vật, "BATTLE" = Trận chiến
    }

    private lateinit var rvContent: RecyclerView
    private lateinit var progressBar: ProgressBar
    private lateinit var etSearch: EditText
    private lateinit var layoutSearchAndFilter: LinearLayout

    private lateinit var chipAll: TextView
    private lateinit var chipBattle: TextView
    private lateinit var chipUprising: TextView
    private lateinit var chipDynasty: TextView
    private lateinit var chipCulture: TextView

    private val treeManager = TimelineTreeManager()
    private lateinit var accordionAdapter: AccordionTimelineAdapter
    private var searchDebounceJob: kotlinx.coroutines.Job? = null

    private lateinit var scaleGestureDetector: ScaleGestureDetector
    private var isScalingHandled = false
    private var accumulatedScale = 1.0f
    private var targetView: View? = null
    private var targetNode: TimelineNode? = null
    private var targetPosition: Int = -1

    override fun onCreateView(
        inflater: LayoutInflater, container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        val view = inflater.inflate(R.layout.fragment_discovery, container, false)

        val btnBack = view.findViewById<ImageView>(R.id.btnBack)
        btnBack.visibility = View.VISIBLE
        btnBack.setOnClickListener {
            val query = etSearch.text.toString().trim()
            if (query.isNotEmpty()) {
                etSearch.setText("")
                updateChipStyles(R.id.chipAll)
                updateFlatList()
            } else {
                requireActivity().findViewById<BottomNavigationView>(R.id.bottom_nav)?.selectedItemId = R.id.nav_home
            }
        }

        view.findViewById<TextView>(R.id.tvMainTitle).text = "HÀNH TRÌNH THỜI GIAN"
        view.findViewById<TextView>(R.id.tvSubtitle).text = "Dòng Chảy Lịch Sử Việt Nam"

        layoutSearchAndFilter = view.findViewById(R.id.layoutSearchAndFilter)
        etSearch = view.findViewById(R.id.etSearch)
        rvContent = view.findViewById(R.id.rvContent)
        progressBar = view.findViewById(R.id.progressBar)

        chipAll = view.findViewById(R.id.chipAll)
        chipBattle = view.findViewById(R.id.chipBattle)
        chipUprising = view.findViewById(R.id.chipUprising)
        chipDynasty = view.findViewById(R.id.chipDynasty)
        chipCulture = view.findViewById(R.id.chipCulture)

        setupRecyclerView()
        setupPinchZoomGesture()
        setupSearch()
        setupFilterChips()
        loadAllTimelineDataFromApi()

        return view
    }

    override fun onResume() {
        super.onResume()
        checkAndApplyCategoryPreset()
    }

    override fun onHiddenChanged(hidden: Boolean) {
        super.onHiddenChanged(hidden)
        if (!hidden && isAdded) {
            checkAndApplyCategoryPreset()
        }
    }

    private fun checkAndApplyCategoryPreset() {
        val preset = pendingCategoryPreset ?: return
        pendingCategoryPreset = null

        when (preset) {
            "BATTLE" -> {
                updateChipStyles(R.id.chipBattle)
                filterByKeywords(listOf("Trận", "Chiến", "Bạch Đằng", "Điện Biên Phủ"))
            }
            "CHARACTER" -> {
                filterCharacterEvents()
            }
            else -> {
                updateChipStyles(R.id.chipAll)
                etSearch.setText("")
                updateFlatList()
            }
        }
    }

    private fun setupFilterChips() {
        chipAll.setOnClickListener {
            updateChipStyles(R.id.chipAll)
            etSearch.setText("")
            updateFlatList()
        }

        chipBattle.setOnClickListener {
            updateChipStyles(R.id.chipBattle)
            filterByKeywords(listOf("Trận", "Chiến", "Bạch Đằng", "Điện Biên Phủ", "Đống Đa", "Vạn Kiếp", "Chi Lăng"))
        }

        chipUprising.setOnClickListener {
            updateChipStyles(R.id.chipUprising)
            filterByKeywords(listOf("Khởi nghĩa", "Nổi dậy", "khởi nghĩa", "nổi dậy"))
        }

        chipDynasty.setOnClickListener {
            updateChipStyles(R.id.chipDynasty)
            filterByKeywords(listOf("Triều", "Nhà ", "Vương triều", "Lý", "Trần", "Lê", "Nguyễn", "Hồ", "Đinh", "Ngô"))
        }

        chipCulture.setOnClickListener {
            updateChipStyles(R.id.chipCulture)
            filterByKeywords(listOf("Văn hóa", "Văn miếu", "Chùa", "Thành", "Kinh đô", "Sách", "Chiếu", "Hồng Bàng", "Di tích"))
        }
    }

    private fun updateChipStyles(selectedId: Int) {
        val chips = listOf(chipAll, chipBattle, chipUprising, chipDynasty, chipCulture)
        for (chip in chips) {
            if (chip.id == selectedId) {
                chip.setBackgroundResource(R.drawable.bg_badge_gold)
                chip.setTextColor(ContextCompat.getColor(requireContext(), R.color.app_bg))
            } else {
                chip.setBackgroundResource(R.drawable.bg_search_bar)
                chip.setTextColor(ContextCompat.getColor(requireContext(), R.color.app_text_primary))
            }
        }
    }

    private fun filterByKeywords(keywords: List<String>) {
        progressBar.visibility = View.VISIBLE
        lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(requireContext())
            val offlineItems = dbHelper.getAllOfflineStreamItems()
            val completedEventIds = dbHelper.getCompletedEventIds()

            val filteredItems = offlineItems.filter { item ->
                val title = item.ten_sukien ?: ""
                val summary = item.noi_dung_tom_tat ?: ""
                keywords.any { kw -> title.contains(kw, ignoreCase = true) || summary.contains(kw, ignoreCase = true) }
            }

            val searchNodes = filteredItems.map { item ->
                val day = item.ngay_dien_ra ?: 1
                val month = item.thang_dien_ra ?: 1
                val year = item.nam_dien_ra ?: 0
                val dateStr = String.format("%02d/%02d/%d", day, month, year)

                TimelineNode.EventNode(
                    parentEraId = item.id_giai_doan ?: 0,
                    parentYear = year,
                    monthNumber = month,
                    eventId = item.id,
                    title = item.ten_sukien ?: "Sự kiện lịch sử",
                    formattedDate = dateStr,
                    summary = item.noi_dung_tom_tat ?: "Không có mô tả.",
                    thumbnailUrl = item.thumbnail_url,
                    isCompleted = completedEventIds.contains(item.id),
                    isDirectUnderEra = true
                )
            }

            lifecycleScope.launch(Dispatchers.Main) {
                progressBar.visibility = View.GONE
                if (searchNodes.isEmpty()) {
                    Toast.makeText(requireContext(), "Không tìm thấy dữ liệu phù hợp", Toast.LENGTH_SHORT).show()
                    updateFlatList()
                } else {
                    accordionAdapter.submitList(searchNodes)
                }
            }
        }
    }

    private fun filterCharacterEvents() {
        etSearch.setText("")
        progressBar.visibility = View.VISIBLE
        Toast.makeText(requireContext(), "Đang lọc: Nhân vật lịch sử", Toast.LENGTH_SHORT).show()

        lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(requireContext())
            val offlineItems = dbHelper.getAllOfflineStreamItems()
            val completedEventIds = dbHelper.getCompletedEventIds()

            val charKeywords = listOf("Vương", "Đế", "Bà ", "Trần ", "Lê ", "Nguyễn ", "Lý ", "Ngô ", "Đinh ", "Hồ ")

            val filteredItems = offlineItems.filter { item ->
                val title = item.ten_sukien ?: ""
                charKeywords.any { kw -> title.contains(kw, ignoreCase = true) }
            }

            val searchNodes = filteredItems.map { item ->
                val day = item.ngay_dien_ra ?: 1
                val month = item.thang_dien_ra ?: 1
                val year = item.nam_dien_ra ?: 0
                val dateStr = String.format("%02d/%02d/%d", day, month, year)

                TimelineNode.EventNode(
                    parentEraId = item.id_giai_doan ?: 0,
                    parentYear = year,
                    monthNumber = month,
                    eventId = item.id,
                    title = item.ten_sukien ?: "Sự kiện lịch sử",
                    formattedDate = dateStr,
                    summary = item.noi_dung_tom_tat ?: "Không có mô tả.",
                    thumbnailUrl = item.thumbnail_url,
                    isCompleted = completedEventIds.contains(item.id),
                    isDirectUnderEra = true
                )
            }

            lifecycleScope.launch(Dispatchers.Main) {
                progressBar.visibility = View.GONE
                if (searchNodes.isEmpty()) {
                    Toast.makeText(requireContext(), "Không tìm thấy dữ liệu nhân vật", Toast.LENGTH_SHORT).show()
                    updateFlatList()
                } else {
                    accordionAdapter.submitList(searchNodes)
                }
            }
        }
    }

    private fun setupRecyclerView() {
        val layoutManager = LinearLayoutManager(requireContext())
        rvContent.layoutManager = layoutManager
        (rvContent.itemAnimator as? androidx.recyclerview.widget.SimpleItemAnimator)?.supportsChangeAnimations = false

        accordionAdapter = AccordionTimelineAdapter { node ->
            handleNodeClick(node)
        }
        rvContent.adapter = accordionAdapter
        rvContent.setItemViewCacheSize(20)

        // Tự ẩn/hiện layoutSearchAndFilter mượt, có cooldown chống giật phản hồi khi resize
        var lastHeaderToggleMs = 0L
        rvContent.addOnScrollListener(object : RecyclerView.OnScrollListener() {
            override fun onScrolled(recyclerView: RecyclerView, dx: Int, dy: Int) {
                super.onScrolled(recyclerView, dx, dy)
                if (!::layoutSearchAndFilter.isInitialized) return
                val now = System.currentTimeMillis()
                if (now - lastHeaderToggleMs < 350L) return
                val lm = recyclerView.layoutManager as? LinearLayoutManager ?: return
                val firstVisible = lm.findFirstVisibleItemPosition()
                if (dy > 45 && firstVisible >= 2 && layoutSearchAndFilter.visibility == View.VISIBLE) {
                    lastHeaderToggleMs = now
                    layoutSearchAndFilter.visibility = View.GONE
                } else if ((dy < -45 || (firstVisible == 0 && !recyclerView.canScrollVertically(-1))) && layoutSearchAndFilter.visibility == View.GONE) {
                    lastHeaderToggleMs = now
                    layoutSearchAndFilter.visibility = View.VISIBLE
                }
            }
        })

        // Chống xung đột giữa Cuộn dọc và Gesture Zoom 2 ngón tay
        rvContent.addOnItemTouchListener(object : RecyclerView.SimpleOnItemTouchListener() {
            override fun onInterceptTouchEvent(rv: RecyclerView, e: MotionEvent): Boolean {
                scaleGestureDetector.onTouchEvent(e)
                if (e.pointerCount > 1) {
                    rv.requestDisallowInterceptTouchEvent(true)
                }
                return false
            }
        })
    }

    private fun handleNodeClick(node: TimelineNode) {
        Log.d("DiscoveryFrag", "handleNodeClick: ${node.id}")
        when (node) {
            is TimelineNode.EraNode -> {
                val currentSearch = etSearch.text.toString().trim()
                if (currentSearch.isNotEmpty()) {
                    etSearch.setText("")
                }
                val isExpanded = treeManager.toggleEra(node.eraId)
                Log.d("DiscoveryFrag", "Era ${node.eraId} isExpanded: $isExpanded")
                if (isExpanded && treeManager.yearMap[node.eraId] == null) {
                    fetchYearsForEra(node.eraId)
                } else {
                    updateFlatListAndScrollTo(node)
                }
            }
            is TimelineNode.YearNode -> {
                val isExpanded = treeManager.toggleYear(node.parentEraId, node.year)
                Log.d("DiscoveryFrag", "Year ${node.year} isExpanded: $isExpanded")
                val key = "${node.parentEraId}_${node.year}"
                if (isExpanded && treeManager.yearDetailMap[key] == null) {
                    fetchYearDetail(node.parentEraId, node.year)
                } else {
                    updateFlatListAndScrollTo(node)
                }
            }
            is TimelineNode.EventNode -> {
                val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                    putExtra("EXTRA_EVENT_ID", node.eventId)
                }
                startActivity(intent)
            }
            is TimelineNode.MonthHeaderNode -> {}
        }
    }

    private fun setupSearch() {
        etSearch.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_SEARCH || actionId == EditorInfo.IME_ACTION_DONE) {
                searchDebounceJob?.cancel()
                val query = etSearch.text.toString().trim()
                if (query.isNotEmpty()) {
                    performSearchEvents(query)
                } else {
                    updateFlatList()
                }
                true
            } else false
        }

        // Cho phép bấm trực tiếp vào icon kính lúp (drawableEnd) ở bên phải ô tìm kiếm
        etSearch.setOnTouchListener { v, event ->
            if (event.action == android.view.MotionEvent.ACTION_UP) {
                val drawableEnd = etSearch.compoundDrawablesRelative[2] ?: etSearch.compoundDrawables[2]
                if (drawableEnd != null && event.x >= (etSearch.width - etSearch.paddingEnd - drawableEnd.bounds.width() - 24)) {
                    searchDebounceJob?.cancel()
                    val query = etSearch.text.toString().trim()
                    if (query.isNotEmpty()) {
                        performSearchEvents(query)
                    } else {
                        updateFlatList()
                    }
                    v.performClick()
                    return@setOnTouchListener true
                }
            }
            false
        }

        etSearch.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                searchDebounceJob?.cancel()
                val q = s?.toString()?.trim().orEmpty()
                if (q.isEmpty()) {
                    updateFlatList()
                } else {
                    searchDebounceJob = viewLifecycleOwner.lifecycleScope.launch {
                        kotlinx.coroutines.delay(450L)
                        performSearchEvents(q)
                    }
                }
            }
            override fun afterTextChanged(s: Editable?) {}
        })
    }

    private fun CharSequence?.isNull_or_empty(): Boolean {
        return this == null || this.trim().isEmpty()
    }

    private fun performSearchEvents(query: String) {
        progressBar.visibility = View.VISIBLE
        lifecycleScope.launch {
            try {
                val dbHelper = OfflineDatabaseHelper(requireContext())
                val completedEventIds = dbHelper.getCompletedEventIds()
                val searchResponse = RetrofitClient.homeContextApi.searchTimeline(query = query, backboneEvents = true)
                progressBar.visibility = View.GONE

                val matchedEras = searchResponse.matchedEras.orEmpty()
                val matchedEvents = searchResponse.events.orEmpty()

                if (matchedEras.isEmpty() && matchedEvents.isEmpty()) {
                    Toast.makeText(requireContext(), "Không tìm thấy kết quả nào cho: $query", Toast.LENGTH_SHORT).show()
                    updateFlatList()
                    return@launch
                }

                val searchNodes = mutableListOf<TimelineNode>()

                // Ghim các matched_eras lên đầu danh sách kết quả tìm kiếm
                for (eraDto in matchedEras) {
                    val eraId = eraDto.id ?: continue
                    val offlineEvents = dbHelper.getAllOfflineStreamItems().filter { it.id_giai_doan == eraId }
                    val readCount = completedEventIds.count { evId -> offlineEvents.any { it.id == evId } }
                    val summary = offlineEvents.mapNotNull { it.ten_sukien }.distinct().take(3).joinToString(", ")

                    searchNodes.add(
                        TimelineNode.EraNode(
                            eraId = eraId,
                            title = eraDto.ten_giai_doan ?: "Thời kỳ $eraId",
                            yearRange = "Thời kỳ lịch sử",
                            summary = if (summary.isNotEmpty()) summary else "Khám phá các sự kiện thuộc thời kỳ này",
                            eventCount = offlineEvents.size,
                            readCount = readCount
                        )
                    )
                }

                // Đặt các events bên dưới
                for (item in matchedEvents) {
                    val day = item.ngay_dien_ra ?: 1
                    val month = item.thang_dien_ra ?: 1
                    val year = item.nam_dien_ra ?: 0
                    val dateStr = String.format("%02d/%02d/%d", day, month, year)

                    searchNodes.add(
                        TimelineNode.EventNode(
                            parentEraId = item.id_giai_doan ?: 0,
                            parentYear = year,
                            monthNumber = month,
                            eventId = item.id,
                            title = item.ten_sukien ?: "Sự kiện lịch sử",
                            formattedDate = dateStr,
                            summary = item.noi_dung_tom_tat ?: "Không có mô tả.",
                            thumbnailUrl = item.thumbnail_url,
                            isCompleted = completedEventIds.contains(item.id),
                            isDirectUnderEra = true
                        )
                    )
                }

                accordionAdapter.submitList(searchNodes)
            } catch (e: Exception) {
                progressBar.visibility = View.GONE
                Log.e("DiscoveryFrag", "Error searching events online, switching to offline search", e)
                performSearchOffline(query)
            }
        }
    }

    private fun performSearchOffline(query: String) {
        lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(requireContext())
            val completedEventIds = dbHelper.getCompletedEventIds()
            val searchItems = dbHelper.searchOfflineEvents(query, 30)

            val searchNodes = searchItems.map { item ->
                val day = item.ngay_dien_ra ?: 1
                val month = item.thang_dien_ra ?: 1
                val year = item.nam_dien_ra ?: 0
                val dateStr = String.format("%02d/%02d/%d", day, month, year)

                TimelineNode.EventNode(
                    parentEraId = item.id_giai_doan ?: 0,
                    parentYear = year,
                    monthNumber = month,
                    eventId = item.id,
                    title = item.ten_sukien ?: "Sự kiện lịch sử",
                    formattedDate = dateStr,
                    summary = item.noi_dung_tom_tat ?: "Không có mô tả.",
                    thumbnailUrl = item.thumbnail_url,
                    isCompleted = completedEventIds.contains(item.id),
                    isDirectUnderEra = true
                )
            }

            lifecycleScope.launch(Dispatchers.Main) {
                progressBar.visibility = View.GONE
                if (searchNodes.isEmpty()) {
                    Toast.makeText(requireContext(), "Không tìm thấy kết quả Offline cho: $query", Toast.LENGTH_SHORT).show()
                    updateFlatList()
                } else {
                    accordionAdapter.submitList(searchNodes)
                }
            }
        }
    }

    private fun setupPinchZoomGesture() {
        scaleGestureDetector = ScaleGestureDetector(requireContext(), object : ScaleGestureDetector.SimpleOnScaleGestureListener() {

            override fun onScaleBegin(detector: ScaleGestureDetector): Boolean {
                accumulatedScale = 1.0f
                isScalingHandled = false

                val focusX = detector.focusX
                val focusY = detector.focusY
                targetView = rvContent.findChildViewUnder(focusX, focusY)
                if (targetView != null) {
                    val pos = rvContent.getChildAdapterPosition(targetView!!)
                    if (pos in 0 until accordionAdapter.itemCount) {
                        targetPosition = pos
                        targetNode = accordionAdapter.currentList[pos]
                    } else {
                        targetNode = null
                    }
                } else {
                    targetNode = null
                }
                return true
            }

            override fun onScale(detector: ScaleGestureDetector): Boolean {
                if (isScalingHandled || targetNode == null) return false

                accumulatedScale *= detector.scaleFactor

                targetView?.let { view ->
                    val clampedScale = accumulatedScale.coerceIn(0.85f, 1.15f)
                    view.scaleX = clampedScale
                    view.scaleY = clampedScale
                }

                if (accumulatedScale > 1.18f) { // Zoom IN
                    isScalingHandled = true
                    resetTargetViewScale()
                    targetView?.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
                    handleZoomInOnNode(targetNode!!, targetPosition)
                    return true
                } else if (accumulatedScale < 0.82f) { // Zoom OUT
                    isScalingHandled = true
                    resetTargetViewScale()
                    targetView?.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
                    handleZoomOutOnNode(targetNode!!, targetPosition)
                    return true
                }
                return true
            }

            override fun onScaleEnd(detector: ScaleGestureDetector) {
                resetTargetViewScale()
                isScalingHandled = false
                targetNode = null
                targetView = null
                accumulatedScale = 1.0f
                super.onScaleEnd(detector)
            }
        })
    }

    private fun resetTargetViewScale() {
        targetView?.animate()
            ?.scaleX(1.0f)
            ?.scaleY(1.0f)
            ?.setDuration(150)
            ?.start()
    }

    private fun handleZoomInOnNode(node: TimelineNode, position: Int) {
        when (node) {
            is TimelineNode.EraNode -> {
                if (!node.isExpanded) {
                    val isExpanded = treeManager.toggleEra(node.eraId)
                    if (isExpanded && treeManager.yearMap[node.eraId] == null) {
                        fetchYearsForEra(node.eraId)
                    } else {
                        updateFlatListAndScrollTo(node)
                    }
                }
            }
            is TimelineNode.YearNode -> {
                if (!node.isExpanded) {
                    val isExpanded = treeManager.toggleYear(node.parentEraId, node.year)
                    val key = "${node.parentEraId}_${node.year}"
                    if (isExpanded && treeManager.yearDetailMap[key] == null) {
                        fetchYearDetail(node.parentEraId, node.year)
                    } else {
                        updateFlatListAndScrollTo(node)
                    }
                }
            }
            is TimelineNode.MonthHeaderNode -> {}
            is TimelineNode.EventNode -> {
                val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                    putExtra("EXTRA_EVENT_ID", node.eventId)
                }
                startActivity(intent)
            }
        }
    }

    private fun handleZoomOutOnNode(node: TimelineNode, position: Int) {
        when (node) {
            is TimelineNode.EventNode -> {
                treeManager.collapseYear(node.parentEraId, node.parentYear)
                val parentYearNode = treeManager.buildFlatList().find {
                    it is TimelineNode.YearNode && it.year == node.parentYear && it.parentEraId == node.parentEraId
                }
                updateFlatListAndScrollTo(parentYearNode ?: node)
            }
            is TimelineNode.MonthHeaderNode -> {
                treeManager.collapseYear(node.parentEraId, node.parentYear)
                val parentYearNode = treeManager.buildFlatList().find {
                    it is TimelineNode.YearNode && it.year == node.parentYear && it.parentEraId == node.parentEraId
                }
                updateFlatListAndScrollTo(parentYearNode ?: node)
            }
            is TimelineNode.YearNode -> {
                if (node.isExpanded) {
                    treeManager.collapseYear(node.parentEraId, node.year)
                    updateFlatListAndScrollTo(node)
                } else {
                    treeManager.collapseEra(node.parentEraId)
                    val parentEraNode = treeManager.buildFlatList().find {
                        it is TimelineNode.EraNode && it.eraId == node.parentEraId
                    }
                    updateFlatListAndScrollTo(parentEraNode ?: node)
                }
            }
            is TimelineNode.EraNode -> {
                if (node.isExpanded) {
                    treeManager.collapseEra(node.eraId)
                    updateFlatListAndScrollTo(node)
                }
            }
        }
    }

    /**
     * TÍNH NĂNG OFFLINE-FIRST: Đọc dữ liệu từ SQLite trước tiên (<1s). Sau đó gọi API ngầm nếu có mạng.
     */
    private fun loadAllTimelineDataFromApi() {
        val dbHelper = OfflineDatabaseHelper(requireContext())
        val offlineItems = dbHelper.getAllOfflineStreamItems()

        if (offlineItems.isNotEmpty()) {
            // Hiển thị tức thì <1s từ SQLite DB
            loadTimelineFromOfflineDb()
            // Gọi API ngầm ở background để cập nhật nếu có mạng
            fetchTimelineFromNetwork(isSilentBackground = true)
        } else {
            // DB đang trống (mở app lần đầu), hiện ProgressBar và tải từ API
            progressBar.visibility = View.VISIBLE
            fetchTimelineFromNetwork(isSilentBackground = false)
        }
    }

    private fun fetchTimelineFromNetwork(isSilentBackground: Boolean) {
        lifecycleScope.launch {
            try {
                val allStreamItems = mutableListOf<StreamEventItem>()
                var cursorYear: Int? = null
                var cursorId: Int? = null
                var hasMore = true
                var pageCount = 0

                while (hasMore && pageCount < 25) {
                    pageCount++
                    val response = RetrofitClient.instance.getTimelineStream(
                        limit = 100,
                        cursorYear = cursorYear,
                        cursorId = cursorId
                    )
                    
                    if (response.items.isNotEmpty()) {
                        allStreamItems.addAll(response.items)
                    }

                    hasMore = response.has_more_down == true
                    val nextCursor = response.next_cursor
                    cursorYear = nextCursor?.cursor_year
                    cursorId = nextCursor?.cursor_id

                    if (nextCursor == null || response.items.isEmpty()) break
                }

                if (allStreamItems.isNotEmpty()) {
                    val dbHelper = OfflineDatabaseHelper(requireContext())
                    // Lưu luôn vào SQLite DB để lần sau mở tức thì
                    lifecycleScope.launch(Dispatchers.IO) {
                        val offlineEvents = allStreamItems.map {
                            OfflineEventDto(
                                id = it.id,
                                idGiaiDoan = it.id_giai_doan,
                                tenSukien = it.ten_sukien,
                                namDienRa = it.nam_dien_ra,
                                thangDienRa = it.thang_dien_ra,
                                ngayDienRa = it.ngay_dien_ra,
                                noiDungTomTat = it.noi_dung_tom_tat,
                                thumbnailUrl = it.thumbnail_url
                            )
                        }
                        dbHelper.saveOfflinePack(OfflinePackResponse(events = offlineEvents))
                    }

                    val completedEventIds = dbHelper.getCompletedEventIds()
                    val groupedByEra = allStreamItems
                        .filter { it.id_giai_doan != null && it.ten_giai_doan != null }
                        .groupBy { it.id_giai_doan!! }

                    val eraNodes = groupedByEra.map { (eraId, eventList) ->
                        val eraName = eventList.firstOrNull()?.ten_giai_doan ?: "Thời kỳ lịch sử"
                        val years = eventList.mapNotNull { it.nam_dien_ra }
                        val minYear = years.minOrNull()
                        val maxYear = years.maxOrNull()
                        val startStr = formatYear(minYear)
                        val endStr = formatYear(maxYear)
                        val range = if (startStr == endStr) startStr else "$startStr - $endStr"

                        val summary = eventList.mapNotNull { it.ten_sukien }.distinct().take(3).joinToString(", ")
                        val readCount = eventList.count { completedEventIds.contains(it.id) }

                        val yearTreeNodes = mutableListOf<TimelineNode>()
                        val groupedByYear = eventList.filter { it.nam_dien_ra != null }.groupBy { it.nam_dien_ra!! }

                        for ((year, yearEvents) in groupedByYear.entries.sortedBy { it.key }) {
                            if (yearEvents.size == 1) {
                                val singleEvent = yearEvents.first()
                                val day = singleEvent.ngay_dien_ra ?: 1
                                val month = singleEvent.thang_dien_ra ?: 1
                                val dateStr = String.format("%02d/%02d/%d", day, month, year)

                                yearTreeNodes.add(
                                    TimelineNode.EventNode(
                                        parentEraId = eraId,
                                        parentYear = year,
                                        monthNumber = month,
                                        eventId = singleEvent.id,
                                        title = singleEvent.ten_sukien ?: "Sự kiện lịch sử",
                                        formattedDate = dateStr,
                                        summary = singleEvent.noi_dung_tom_tat ?: "Không có mô tả.",
                                        thumbnailUrl = singleEvent.thumbnail_url,
                                        isCompleted = completedEventIds.contains(singleEvent.id),
                                        isDirectUnderEra = true
                                    )
                                )
                            } else {
                                val firstTitle = yearEvents.firstOrNull()?.ten_sukien ?: ""
                                yearTreeNodes.add(
                                    TimelineNode.YearNode(
                                        parentEraId = eraId,
                                        year = year,
                                        eventCount = yearEvents.size,
                                        subtitle = "$firstTitle +${yearEvents.size - 1} sự kiện khác"
                                    )
                                )
                            }
                        }

                        treeManager.setYearsForEra(eraId, yearTreeNodes)

                        TimelineNode.EraNode(
                            eraId = eraId,
                            title = eraName,
                            yearRange = range,
                            summary = summary,
                            eventCount = eventList.size,
                            readCount = readCount
                        )
                    }.sortedBy { it.eraId }

                    treeManager.setEras(eraNodes)
                    if (pendingCategoryPreset != null) {
                        checkAndApplyCategoryPreset()
                    } else {
                        updateFlatList()
                    }
                    if (!isSilentBackground) {
                        Toast.makeText(requireContext(), "Đã tải đủ ${eraNodes.size} Thời kỳ lịch sử", Toast.LENGTH_SHORT).show()
                    }
                } else {
                    loadTimelineFromOfflineDb()
                }
            } catch (e: Exception) {
                Log.e("DiscoveryFrag", "Network fetch failed", e)
                val dbHelper = OfflineDatabaseHelper(requireContext())
                if (dbHelper.getAllOfflineStreamItems().isEmpty()) {
                    Toast.makeText(requireContext(), "Cần kết nối mạng cho lần tải dữ liệu đầu tiên", Toast.LENGTH_LONG).show()
                } else {
                    loadTimelineFromOfflineDb()
                }
            } finally {
                progressBar.visibility = View.GONE
            }
        }
    }

    private fun loadTimelineFromOfflineDb() {
        lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(requireContext())
            val offlineItems = dbHelper.getAllOfflineStreamItems()
            val completedEventIds = dbHelper.getCompletedEventIds()

            val groupedByEra = offlineItems
                .filter { it.id_giai_doan != null && it.ten_giai_doan != null }
                .groupBy { it.id_giai_doan!! }

            val eraNodes = groupedByEra.map { (eraId, eventList) ->
                val eraName = eventList.firstOrNull()?.ten_giai_doan ?: "Thời kỳ lịch sử"
                val years = eventList.mapNotNull { it.nam_dien_ra }
                val minYear = years.minOrNull()
                val maxYear = years.maxOrNull()
                val startStr = formatYear(minYear)
                val endStr = formatYear(maxYear)
                val range = if (startStr == endStr) startStr else "$startStr - $endStr"

                val summary = eventList.mapNotNull { it.ten_sukien }.distinct().take(3).joinToString(", ")
                val readCount = eventList.count { completedEventIds.contains(it.id) }

                val yearTreeNodes = mutableListOf<TimelineNode>()
                val groupedByYear = eventList.filter { it.nam_dien_ra != null }.groupBy { it.nam_dien_ra!! }

                for ((year, yearEvents) in groupedByYear.entries.sortedBy { it.key }) {
                    if (yearEvents.size == 1) {
                        val singleEvent = yearEvents.first()
                        val day = singleEvent.ngay_dien_ra ?: 1
                        val month = singleEvent.thang_dien_ra ?: 1
                        val dateStr = String.format("%02d/%02d/%d", day, month, year)

                        yearTreeNodes.add(
                            TimelineNode.EventNode(
                                parentEraId = eraId,
                                parentYear = year,
                                monthNumber = month,
                                eventId = singleEvent.id,
                                title = singleEvent.ten_sukien ?: "Sự kiện lịch sử",
                                formattedDate = dateStr,
                                summary = singleEvent.noi_dung_tom_tat ?: "Không có mô tả.",
                                thumbnailUrl = singleEvent.thumbnail_url,
                                isCompleted = completedEventIds.contains(singleEvent.id),
                                isDirectUnderEra = true
                            )
                        )
                    } else {
                        val firstTitle = yearEvents.firstOrNull()?.ten_sukien ?: ""
                        yearTreeNodes.add(
                            TimelineNode.YearNode(
                                parentEraId = eraId,
                                year = year,
                                eventCount = yearEvents.size,
                                subtitle = "$firstTitle +${yearEvents.size - 1} sự kiện khác"
                            )
                        )
                    }
                }

                treeManager.setYearsForEra(eraId, yearTreeNodes)

                TimelineNode.EraNode(
                    eraId = eraId,
                    title = eraName,
                    yearRange = range,
                    summary = summary,
                    eventCount = eventList.size,
                    readCount = readCount
                )
            }.sortedBy { it.eraId }

            treeManager.setEras(eraNodes)
            lifecycleScope.launch(Dispatchers.Main) {
                progressBar.visibility = View.GONE
                if (pendingCategoryPreset != null) {
                    checkAndApplyCategoryPreset()
                } else {
                    updateFlatList()
                }
            }
        }
    }

    private fun fetchYearsForEra(eraId: Int) {
        progressBar.visibility = View.VISIBLE
        lifecycleScope.launch {
            try {
                val dbHelper = OfflineDatabaseHelper(requireContext())
                val completedEventIds = dbHelper.getCompletedEventIds()
                val response = RetrofitClient.instance.getTimelineStream(100, eraId)
                val items = response.items.filter { it.id_giai_doan == eraId }
                val groupedByYear = items.filter { it.nam_dien_ra != null }.groupBy { it.nam_dien_ra!! }

                val yearTreeNodes = mutableListOf<TimelineNode>()
                for ((year, yearEvents) in groupedByYear.entries.sortedBy { it.key }) {
                    if (yearEvents.size == 1) {
                        val singleEvent = yearEvents.first()
                        val day = singleEvent.ngay_dien_ra ?: 1
                        val month = singleEvent.thang_dien_ra ?: 1
                        val dateStr = String.format("%02d/%02d/%d", day, month, year)

                        yearTreeNodes.add(
                            TimelineNode.EventNode(
                                parentEraId = eraId,
                                parentYear = year,
                                monthNumber = month,
                                eventId = singleEvent.id,
                                title = singleEvent.ten_sukien ?: "Sự kiện lịch sử",
                                formattedDate = dateStr,
                                summary = singleEvent.noi_dung_tom_tat ?: "Không có mô tả.",
                                thumbnailUrl = singleEvent.thumbnail_url,
                                isCompleted = completedEventIds.contains(singleEvent.id),
                                isDirectUnderEra = true
                            )
                        )
                    } else {
                        val firstTitle = yearEvents.firstOrNull()?.ten_sukien ?: ""
                        yearTreeNodes.add(
                            TimelineNode.YearNode(
                                parentEraId = eraId,
                                year = year,
                                eventCount = yearEvents.size,
                                subtitle = "$firstTitle +${yearEvents.size - 1} sự kiện khác"
                            )
                        )
                    }
                }

                treeManager.setYearsForEra(eraId, yearTreeNodes)
                updateFlatList()
            } catch (e: Exception) {
                Log.e("DiscoveryFrag", "Error fetching years", e)
                updateFlatList()
            } finally {
                progressBar.visibility = View.GONE
            }
        }
    }

    private fun fetchYearDetail(eraId: Int, year: Int) {
        progressBar.visibility = View.VISIBLE
        lifecycleScope.launch {
            try {
                val dbHelper = OfflineDatabaseHelper(requireContext())
                val completedEventIds = dbHelper.getCompletedEventIds()
                val response = RetrofitClient.instance.getYearDetail(year)
                val detailNodes = mutableListOf<TimelineNode>()

                for (month in response.months) {
                    detailNodes.add(
                        TimelineNode.MonthHeaderNode(
                            parentEraId = eraId,
                            parentYear = year,
                            monthNumber = month.thang,
                            label = month.label
                        )
                    )
                    for (event in month.events) {
                        val day = event.ngay_dien_ra ?: 1
                        val m = event.thang_dien_ra ?: 1
                        val y = event.nam_dien_ra ?: year
                        val formattedDate = String.format("%02d/%02d/%d", day, m, y)

                        detailNodes.add(
                            TimelineNode.EventNode(
                                parentEraId = eraId,
                                parentYear = year,
                                monthNumber = month.thang,
                                eventId = event.id,
                                title = event.ten_sukien,
                                formattedDate = formattedDate,
                                summary = event.noi_dung_tom_tat ?: "Không có mô tả chi tiết.",
                                thumbnailUrl = event.thumbnail_url,
                                isCompleted = completedEventIds.contains(event.id)
                            )
                        )
                    }
                }

                treeManager.setYearDetails(eraId, year, detailNodes)
                updateFlatList()
            } catch (e: Exception) {
                Log.e("DiscoveryFrag", "Error fetching year detail, loading offline", e)
                loadYearDetailFromOfflineDb(eraId, year)
            } finally {
                progressBar.visibility = View.GONE
            }
        }
    }

    private fun loadYearDetailFromOfflineDb(eraId: Int, year: Int) {
        lifecycleScope.launch(Dispatchers.IO) {
            val dbHelper = OfflineDatabaseHelper(requireContext())
            val completedEventIds = dbHelper.getCompletedEventIds()
            val response = dbHelper.getOfflineYearDetail(year)
            val detailNodes = mutableListOf<TimelineNode>()

            for (month in response.months) {
                detailNodes.add(
                    TimelineNode.MonthHeaderNode(
                        parentEraId = eraId,
                        parentYear = year,
                        monthNumber = month.thang,
                        label = month.label
                    )
                )
                for (event in month.events) {
                    val day = event.ngay_dien_ra ?: 1
                    val m = event.thang_dien_ra ?: 1
                    val y = event.nam_dien_ra ?: year
                    val formattedDate = String.format("%02d/%02d/%d", day, m, y)

                    detailNodes.add(
                        TimelineNode.EventNode(
                            parentEraId = eraId,
                            parentYear = year,
                            monthNumber = month.thang,
                            eventId = event.id,
                            title = event.ten_sukien,
                            formattedDate = formattedDate,
                            summary = event.noi_dung_tom_tat ?: "Không có mô tả chi tiết.",
                            thumbnailUrl = event.thumbnail_url,
                            isCompleted = completedEventIds.contains(event.id)
                        )
                    )
                }
            }

            treeManager.setYearDetails(eraId, year, detailNodes)
            lifecycleScope.launch(Dispatchers.Main) {
                progressBar.visibility = View.GONE
                updateFlatList()
            }
        }
    }

    private fun updateFlatList() {
        val newFlatList = treeManager.buildFlatList()
        accordionAdapter.submitList(newFlatList)
    }

    private fun updateFlatListAndScrollTo(targetNode: TimelineNode) {
        val newFlatList = treeManager.buildFlatList()
        accordionAdapter.submitList(newFlatList) {
            val targetPosition = newFlatList.indexOfFirst { it.id == targetNode.id }
            if (targetPosition != -1) {
                (rvContent.layoutManager as? LinearLayoutManager)?.scrollToPositionWithOffset(targetPosition, 20)
            }
        }
    }

    private fun formatYear(year: Int?): String {
        if (year == null) return "Chưa rõ"
        return if (year < 0) "${-year} TCN" else "$year"
    }
}