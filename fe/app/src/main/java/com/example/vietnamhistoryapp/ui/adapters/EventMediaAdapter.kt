package com.example.vietnamhistoryapp.ui.adapters

import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import com.bumptech.glide.Glide
import com.bumptech.glide.load.engine.DiskCacheStrategy
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.model.EventMediaDto

class EventMediaAdapter(
    private val onItemClick: (EventMediaDto) -> Unit
) : ListAdapter<EventMediaDto, EventMediaAdapter.ViewHolder>(DiffCallback()) {

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val view = LayoutInflater.from(parent.context).inflate(R.layout.item_event_media, parent, false)
        return ViewHolder(view, onItemClick)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        holder.bind(getItem(position))
    }

    class ViewHolder(
        itemView: View,
        private val onItemClick: (EventMediaDto) -> Unit
    ) : RecyclerView.ViewHolder(itemView) {

        private val ivMediaThumb: ImageView = itemView.findViewById(R.id.ivMediaThumb)
        private val ivPlayOverlay: ImageView = itemView.findViewById(R.id.ivPlayOverlay)
        private val tvMediaTitle: TextView = itemView.findViewById(R.id.tvMediaTitle)
        private val tvMediaSource: TextView = itemView.findViewById(R.id.tvMediaSource)

        fun bind(item: EventMediaDto) {
            val fallbackTitle = if (item.loai_media == "YOUTUBE_VIDEO") "Video tư liệu lịch sử" else "Hình ảnh tư liệu lịch sử"
            tvMediaTitle.text = item.tieu_de?.trim().takeUnless { it.isNullOrEmpty() } ?: fallbackTitle
            tvMediaTitle.setTextColor(ContextCompat.getColor(itemView.context, R.color.app_text_primary))
            tvMediaTitle.visibility = View.VISIBLE

            val sourceStr = item.nguon_goc?.trim().takeUnless { it.isNullOrEmpty() } ?: if (item.loai_media == "YOUTUBE_VIDEO") "YouTube / Lưu trữ" else "Tư liệu lịch sử"
            tvMediaSource.text = "Nguồn: $sourceStr"
            tvMediaSource.setTextColor(ContextCompat.getColor(itemView.context, R.color.app_text_secondary))

            if (item.loai_media == "YOUTUBE_VIDEO") {
                ivPlayOverlay.visibility = View.VISIBLE

                val videoId = extractYouTubeVideoId(item.url_link ?: "")
                val youtubeThumbUrl = if (videoId.isNotEmpty()) {
                    "https://img.youtube.com/vi/$videoId/hqdefault.jpg"
                } else {
                    item.url_link
                }

                Glide.with(itemView.context)
                    .load(youtubeThumbUrl)
                    .centerCrop()
                    .diskCacheStrategy(DiskCacheStrategy.ALL)
                    .placeholder(R.drawable.ic_temple)
                    .into(ivMediaThumb)
            } else {
                ivPlayOverlay.visibility = View.GONE

                Glide.with(itemView.context)
                    .load(item.url_link)
                    .centerCrop()
                    .diskCacheStrategy(DiskCacheStrategy.ALL)
                    .placeholder(R.drawable.ic_temple)
                    .into(ivMediaThumb)
            }

            itemView.setOnClickListener {
                onItemClick(item)
            }
        }

        private fun extractYouTubeVideoId(url: String): String {
            val pattern = "(?<=watch\\?v=|/videos/|embed/|youtu.be/|/v/|/e/|watch\\?v%3D|watch\\?app=desktop&v=)[^#&?]*"
            val regex = Regex(pattern)
            val match = regex.find(url)
            return match?.value ?: ""
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<EventMediaDto>() {
        override fun areItemsTheSame(oldItem: EventMediaDto, newItem: EventMediaDto): Boolean {
            return oldItem.id == newItem.id
        }

        override fun areContentsTheSame(oldItem: EventMediaDto, newItem: EventMediaDto): Boolean {
            return oldItem == newItem
        }
    }
}