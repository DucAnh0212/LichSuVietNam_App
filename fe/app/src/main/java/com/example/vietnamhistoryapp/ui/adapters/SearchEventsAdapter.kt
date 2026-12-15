package com.example.vietnamhistoryapp.ui.adapters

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
import com.example.vietnamhistoryapp.data.model.SearchEventItemDto
import com.example.vietnamhistoryapp.utils.DateFormatterUtils

class SearchEventsAdapter(
    private val onItemClick: (SearchEventItemDto) -> Unit
) : ListAdapter<SearchEventItemDto, SearchEventsAdapter.ViewHolder>(DiffCallback()) {

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val view = LayoutInflater.from(parent.context).inflate(R.layout.item_search_event, parent, false)
        return ViewHolder(view, onItemClick)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        holder.bind(getItem(position))
    }

    class ViewHolder(itemView: View, val onItemClick: (SearchEventItemDto) -> Unit) : RecyclerView.ViewHolder(itemView) {
        private val ivSearchThumbnail: ImageView = itemView.findViewById(R.id.ivSearchThumbnail)
        private val tvSearchDateBadge: TextView = itemView.findViewById(R.id.tvSearchDateBadge)
        private val tvSearchEraBadge: TextView = itemView.findViewById(R.id.tvSearchEraBadge)
        private val tvSearchTitle: TextView = itemView.findViewById(R.id.tvSearchTitle)
        private val tvSearchSummary: TextView = itemView.findViewById(R.id.tvSearchSummary)
        private var item: SearchEventItemDto? = null

        init {
            itemView.setOnClickListener { item?.let { onItemClick(it) } }
        }

        fun bind(data: SearchEventItemDto) {
            item = data
            tvSearchTitle.text = data.ten_sukien ?: "Sự kiện lịch sử"
            tvSearchEraBadge.text = data.ten_giai_doan ?: "Lịch sử VN"
            tvSearchDateBadge.text = DateFormatterUtils.formatDate(data.ngay_dien_ra, data.thang_dien_ra, data.nam_dien_ra)
            tvSearchSummary.text = data.noi_dung_tom_tat ?: "Không có tóm tắt chi tiết."

            if (!data.thumbnail_url.isNullOrBlank()) {
                ivSearchThumbnail.visibility = View.VISIBLE
                Glide.with(itemView.context)
                    .load(data.thumbnail_url)
                    .override(250, 250)
                    .centerCrop()
                    .diskCacheStrategy(DiskCacheStrategy.ALL)
                    .placeholder(R.drawable.ic_temple)
                    .into(ivSearchThumbnail)
            } else {
                ivSearchThumbnail.visibility = View.GONE
                Glide.with(itemView.context).clear(ivSearchThumbnail)
            }
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<SearchEventItemDto>() {
        override fun areItemsTheSame(oldItem: SearchEventItemDto, newItem: SearchEventItemDto): Boolean {
            return oldItem.id == newItem.id
        }

        override fun areContentsTheSame(oldItem: SearchEventItemDto, newItem: SearchEventItemDto): Boolean {
            return oldItem == newItem
        }
    }
}
