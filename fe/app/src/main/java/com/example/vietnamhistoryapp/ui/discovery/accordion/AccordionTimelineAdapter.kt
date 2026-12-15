package com.example.vietnamhistoryapp.ui.discovery.accordion

import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.TextView
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import com.bumptech.glide.Glide
import com.bumptech.glide.load.engine.DiskCacheStrategy
import com.example.vietnamhistoryapp.R

class AccordionTimelineAdapter(
    private val onNodeClick: (TimelineNode) -> Unit
) : ListAdapter<TimelineNode, RecyclerView.ViewHolder>(DiffCallback()) {

    companion object {
        const val VIEW_TYPE_ERA = 0
        const val VIEW_TYPE_YEAR = 1
        const val VIEW_TYPE_MONTH_HEADER = 2
        const val VIEW_TYPE_EVENT = 3
    }

    override fun getItemViewType(position: Int): Int {
        return when (getItem(position)) {
            is TimelineNode.EraNode -> VIEW_TYPE_ERA
            is TimelineNode.YearNode -> VIEW_TYPE_YEAR
            is TimelineNode.MonthHeaderNode -> VIEW_TYPE_MONTH_HEADER
            is TimelineNode.EventNode -> VIEW_TYPE_EVENT
        }
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): RecyclerView.ViewHolder {
        val inflater = LayoutInflater.from(parent.context)
        return when (viewType) {
            VIEW_TYPE_ERA -> EraViewHolder(inflater.inflate(R.layout.item_timeline_era, parent, false), onNodeClick)
            VIEW_TYPE_YEAR -> YearViewHolder(inflater.inflate(R.layout.item_timeline_year, parent, false), onNodeClick)
            VIEW_TYPE_MONTH_HEADER -> MonthHeaderViewHolder(inflater.inflate(R.layout.item_timeline_month_header, parent, false))
            VIEW_TYPE_EVENT -> EventViewHolder(inflater.inflate(R.layout.item_timeline_event, parent, false), onNodeClick)
            else -> throw IllegalArgumentException("Invalid ViewType: $viewType")
        }
    }

    override fun onBindViewHolder(holder: RecyclerView.ViewHolder, position: Int) {
        val nextItem = if (position + 1 < itemCount) getItem(position + 1) else null
        val isVeryLast = (nextItem == null)
        val isNextNewBranch = nextItem == null || nextItem is TimelineNode.EraNode || nextItem is TimelineNode.YearNode || (nextItem is TimelineNode.EventNode && nextItem.isDirectUnderEra)
        when (val item = getItem(position)) {
            is TimelineNode.EraNode -> (holder as EraViewHolder).bind(item, position == 0, isVeryLast)
            is TimelineNode.YearNode -> (holder as YearViewHolder).bind(item, nextItem == null || nextItem is TimelineNode.EraNode, isVeryLast)
            is TimelineNode.MonthHeaderNode -> (holder as MonthHeaderViewHolder).bind(item, isNextNewBranch, isVeryLast)
            is TimelineNode.EventNode -> (holder as EventViewHolder).bind(item, isNextNewBranch, isVeryLast)
        }
    }

    class EraViewHolder(itemView: View, val onNodeClick: (TimelineNode) -> Unit) : RecyclerView.ViewHolder(itemView) {
        private val cardEra: com.google.android.material.card.MaterialCardView? = itemView.findViewById(R.id.cardEra)
        private val viewEraColorBar: View? = itemView.findViewById(R.id.viewEraColorBar)
        private val tvEraTitle: TextView = itemView.findViewById(R.id.tvEraTitle)
        private val tvEraCategoryTag: TextView? = itemView.findViewById(R.id.tvEraCategoryTag)
        private val tvYearRange: TextView = itemView.findViewById(R.id.tvYearRange)
        private val tvSummary: TextView = itemView.findViewById(R.id.tvSummary)
        private val tvEventBadge: TextView = itemView.findViewById(R.id.tvEventBadge)
        private val timelineBranch: TimelineBranchView? = itemView.findViewById(R.id.timelineBranch)
        private var node: TimelineNode.EraNode? = null

        init {
            itemView.setOnClickListener { node?.let { onNodeClick(it) } }
        }

        private fun getEraStyle(eraId: Int): Pair<Int, String> {
            // Bảng màu 7 nhóm Thời kỳ theo ý nghĩa lịch sử (ui-aesthetic-designer):
            return when (eraId) {
                1, 2 -> Pair(android.graphics.Color.parseColor("#C89211"), "Cổ đại")          // Vàng Đồng Đông Sơn (Trống Đồng, Lạc Việt)
                3, 5, 7, 14 -> Pair(android.graphics.Color.parseColor("#64748B"), "Bắc thuộc") // Xám Đá Trầm (giai đoạn mất độc lập)
                4, 6, 8 -> Pair(android.graphics.Color.parseColor("#1B7A63"), "Tự chủ")        // Xanh Ngọc Lục Bảo (vươn lên giành tự chủ)
                20 -> Pair(android.graphics.Color.parseColor("#6D4C6E"), "Thuộc địa")          // Nâu Tím Hoài Cổ (thời kỳ Pháp thuộc)
                21, 22 -> Pair(android.graphics.Color.parseColor("#C81E1E"), "Kháng chiến")    // Đỏ Cách Mạng (cờ đỏ sao vàng, kháng chiến hào hùng)
                23, 24 -> Pair(android.graphics.Color.parseColor("#1D64A6"), "Hiện đại")       // Xanh Dương Hòa Bình & Hội nhập
                else -> Pair(android.graphics.Color.parseColor("#8C4A18"), "Phong kiến")       // Hổ Phách Hoàng Triều (triều đại phong kiến Đại Việt)
            }
        }

        fun bind(item: TimelineNode.EraNode, isFirst: Boolean, isLast: Boolean) {
            node = item
            tvEraTitle.text = item.title
            tvYearRange.text = item.yearRange
            tvSummary.text = item.summary
            tvEventBadge.visibility = View.GONE

            val (eraColor, categoryLabel) = getEraStyle(item.eraId)
            viewEraColorBar?.setBackgroundColor(eraColor)
            cardEra?.strokeColor = androidx.core.graphics.ColorUtils.setAlphaComponent(eraColor, 140)
            tvYearRange.setTextColor(eraColor)
            tvEraCategoryTag?.let { tag ->
                tag.text = categoryLabel
                val bg = (tag.background as? android.graphics.drawable.GradientDrawable)
                    ?: android.graphics.drawable.GradientDrawable().also {
                        it.cornerRadius = 10f * itemView.resources.displayMetrics.density
                        tag.background = it
                    }
                bg.setColor(androidx.core.graphics.ColorUtils.setAlphaComponent(eraColor, 220))
            }

            timelineBranch?.customNodeColor = eraColor
            timelineBranch?.isFirstItem = isFirst
            timelineBranch?.isLastInBranch = isLast
        }
    }

    class YearViewHolder(itemView: View, val onNodeClick: (TimelineNode) -> Unit) : RecyclerView.ViewHolder(itemView) {
        private val tvYearCircle: TextView = itemView.findViewById(R.id.tvYearCircle)
        private val tvYearTitle: TextView = itemView.findViewById(R.id.tvYearTitle)
        private val tvEventCount: TextView = itemView.findViewById(R.id.tvEventCount)
        private val vLineBottom: View? = itemView.findViewById(R.id.vLineBottom)
        private val timelineBranch: TimelineBranchView? = itemView.findViewById(R.id.timelineBranch)
        private var node: TimelineNode.YearNode? = null

        init {
            itemView.setOnClickListener { node?.let { onNodeClick(it) } }
        }

        fun bind(item: TimelineNode.YearNode, isLast: Boolean, isVeryLast: Boolean) {
            node = item
            val yearText = if (item.year < 0) "${-item.year}\nTCN" else "${item.year}"
            tvYearCircle.text = yearText
            tvYearTitle.text = if (item.year < 0) "Năm ${-item.year} TCN" else "Năm ${item.year}"
            tvEventCount.text = item.subtitle ?: "${item.eventCount} sự kiện lịch sử"

            vLineBottom?.visibility = if (item.isExpanded) View.VISIBLE else View.GONE
            timelineBranch?.isLastInBranch = isLast
            timelineBranch?.isVeryLastInList = isVeryLast
            timelineBranch?.showBranchCurve = true
        }
    }

    class MonthHeaderViewHolder(itemView: View) : RecyclerView.ViewHolder(itemView) {
        private val tvMonthLabel: TextView = itemView.findViewById(R.id.tvMonthLabel)
        private val timelineBranch: TimelineBranchView? = itemView.findViewById(R.id.timelineBranch)

        fun bind(item: TimelineNode.MonthHeaderNode, isLast: Boolean, isVeryLast: Boolean) {
            tvMonthLabel.text = item.label
            timelineBranch?.isLastInBranch = isLast
            timelineBranch?.isVeryLastInList = isVeryLast
            timelineBranch?.showBranchCurve = true
        }
    }

    class EventViewHolder(itemView: View, val onNodeClick: (TimelineNode) -> Unit) : RecyclerView.ViewHolder(itemView) {
        private val ivThumbnail: ImageView = itemView.findViewById(R.id.ivThumbnail)
        private val ivEventBgCover: ImageView? = itemView.findViewById(R.id.ivEventBgCover)
        private val viewEventBgScrim: View? = itemView.findViewById(R.id.viewEventBgScrim)
        private val tvDateBadge: TextView = itemView.findViewById(R.id.tvDateBadge)
        private val tvCompletedCheck: TextView? = itemView.findViewById(R.id.tvCompletedCheck)
        private val tvTitle: TextView = itemView.findViewById(R.id.tvTitle)
        private val tvSummary: TextView = itemView.findViewById(R.id.tvSummary)
        private val cardEvent: View = itemView.findViewById(R.id.cardEvent)
        private val timelineBranch: TimelineBranchView? = itemView.findViewById(R.id.timelineBranch)
        private var node: TimelineNode.EventNode? = null

        init {
            itemView.setOnClickListener { node?.let { onNodeClick(it) } }
            cardEvent.setOnClickListener { node?.let { onNodeClick(it) } }
        }

        fun bind(item: TimelineNode.EventNode, isLast: Boolean, isVeryLast: Boolean) {
            node = item
            tvTitle.text = item.title
            tvDateBadge.text = item.formattedDate
            tvCompletedCheck?.visibility = if (item.isCompleted) View.VISIBLE else View.GONE
            tvSummary.text = item.summary
            timelineBranch?.isLastInBranch = isLast
            timelineBranch?.isDirectUnderEra = item.isDirectUnderEra
            timelineBranch?.isVeryLastInList = isVeryLast
            timelineBranch?.showBranchCurve = item.isDirectUnderEra

            if (!item.thumbnailUrl.isNullOrBlank()) {
                ivThumbnail.visibility = View.VISIBLE
                Glide.with(itemView.context)
                    .load(item.thumbnailUrl)
                    .override(250, 250)
                    .centerCrop()
                    .dontAnimate()
                    .diskCacheStrategy(DiskCacheStrategy.ALL)
                    .placeholder(R.drawable.ic_temple)
                    .error(R.drawable.trong_dong)
                    .into(ivThumbnail)

                ivEventBgCover?.let { bgCover ->
                    bgCover.visibility = View.VISIBLE
                    bgCover.alpha = 0.30f
                    viewEventBgScrim?.visibility = View.VISIBLE
                    Glide.with(itemView.context)
                        .load(item.thumbnailUrl)
                        .override(300, 180)
                        .centerCrop()
                        .dontAnimate()
                        .diskCacheStrategy(DiskCacheStrategy.ALL)
                        .into(bgCover)
                }
            } else {
                ivThumbnail.visibility = View.GONE
                Glide.with(itemView.context).clear(ivThumbnail)
                ivEventBgCover?.let { bgCover ->
                    Glide.with(itemView.context).clear(bgCover)
                    bgCover.visibility = View.GONE
                }
                viewEventBgScrim?.visibility = View.GONE
            }
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<TimelineNode>() {
        override fun areItemsTheSame(oldItem: TimelineNode, newItem: TimelineNode): Boolean {
            return oldItem.id == newItem.id
        }

        override fun areContentsTheSame(oldItem: TimelineNode, newItem: TimelineNode): Boolean {
            return oldItem == newItem
        }
    }
}