package com.example.vietnamhistoryapp.ui.adapters

import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.TextView
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.model.CommentDto

class CommentsAdapter(
    private val currentUserId: String?,
    private val onDeleteClick: (CommentDto) -> Unit,
    private val onEditClick: ((CommentDto) -> Unit)? = null,
    private val onReplyClick: ((CommentDto) -> Unit)? = null
) : ListAdapter<CommentDto, CommentsAdapter.ViewHolder>(DiffCallback()) {

    fun submitThreadedComments(rootComments: List<CommentDto>) {
        val flattened = mutableListOf<CommentDto>()
        for (root in rootComments) {
            flattened.add(root)
            root.replies.orEmpty().forEach { reply ->
                flattened.add(reply)
            }
        }
        submitList(flattened)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val view = LayoutInflater.from(parent.context).inflate(R.layout.item_comment, parent, false)
        return ViewHolder(view, currentUserId, onDeleteClick, onEditClick, onReplyClick)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        holder.bind(getItem(position))
    }

    class ViewHolder(
        itemView: View,
        private val currentUserId: String?,
        private val onDeleteClick: (CommentDto) -> Unit,
        private val onEditClick: ((CommentDto) -> Unit)?,
        private val onReplyClick: ((CommentDto) -> Unit)?
    ) : RecyclerView.ViewHolder(itemView) {

        private val tvCommentUser: TextView = itemView.findViewById(R.id.tvCommentUser)
        private val tvCommentTime: TextView = itemView.findViewById(R.id.tvCommentTime)
        private val tvCommentContent: TextView = itemView.findViewById(R.id.tvCommentContent)
        private val btnDeleteComment: ImageView = itemView.findViewById(R.id.btnDeleteComment)
        private val tvReplyComment: TextView? = itemView.findViewById(R.id.tvReplyComment)
        private val viewReplyIndicator: View? = itemView.findViewById(R.id.viewReplyIndicator)

        fun bind(comment: CommentDto) {
            val isReply = comment.parentId != null
            val density = itemView.resources.displayMetrics.density
            val lp = itemView.layoutParams as? ViewGroup.MarginLayoutParams
            if (lp != null) {
                lp.marginStart = if (isReply) (28 * density).toInt() else 0
                itemView.layoutParams = lp
            }
            viewReplyIndicator?.visibility = if (isReply) View.VISIBLE else View.GONE

            tvCommentUser.text = comment.tenHienThi ?: comment.idUser.take(8)
            tvCommentTime.text = comment.thoiGianHienThi
                ?: comment.createdAt?.replace("T", " ")?.take(16)
                ?: ""

            tvCommentContent.text = if (isReply && !comment.replyToName.isNullOrBlank()) {
                "↳ @${comment.replyToName} ${comment.noiDung}"
            } else {
                comment.noiDung
            }

            tvReplyComment?.setOnClickListener {
                onReplyClick?.invoke(comment)
            }

            if (!currentUserId.isNullOrEmpty() && comment.idUser == currentUserId) {
                btnDeleteComment.visibility = View.VISIBLE
                btnDeleteComment.setOnClickListener { onDeleteClick(comment) }

                itemView.setOnLongClickListener {
                    onEditClick?.invoke(comment)
                    true
                }
            } else {
                btnDeleteComment.visibility = View.GONE
                itemView.setOnLongClickListener(null)
            }
        }
    }

    class DiffCallback : DiffUtil.ItemCallback<CommentDto>() {
        override fun areItemsTheSame(oldItem: CommentDto, newItem: CommentDto): Boolean {
            return oldItem.id == newItem.id
        }

        override fun areContentsTheSame(oldItem: CommentDto, newItem: CommentDto): Boolean {
            return oldItem == newItem
        }
    }
}
