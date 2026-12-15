package com.example.vietnamhistoryapp.ui

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.TextView
import androidx.fragment.app.DialogFragment
import com.bumptech.glide.Glide
import com.bumptech.glide.load.engine.DiskCacheStrategy
import com.example.vietnamhistoryapp.R

class FullScreenImageDialog : DialogFragment() {

    private var imageUrl: String? = null
    private var imageTitle: String? = null

    companion object {
        private const val ARG_IMAGE_URL = "ARG_IMAGE_URL"
        private const val ARG_IMAGE_TITLE = "ARG_IMAGE_TITLE"

        fun newInstance(imageUrl: String, imageTitle: String? = null): FullScreenImageDialog {
            val fragment = FullScreenImageDialog()
            val args = Bundle().apply {
                putString(ARG_IMAGE_URL, imageUrl)
                putString(ARG_IMAGE_TITLE, imageTitle)
            }
            fragment.arguments = args
            return fragment
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setStyle(STYLE_NORMAL, android.R.style.Theme_Black_NoTitleBar_Fullscreen)
        imageUrl = arguments?.getString(ARG_IMAGE_URL)
        imageTitle = arguments?.getString(ARG_IMAGE_TITLE)
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        return inflater.inflate(R.layout.dialog_full_screen_image, container, false)
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        val ivFullImage = view.findViewById<ImageView>(R.id.ivFullImage)
        val tvFullImageTitle = view.findViewById<TextView>(R.id.tvFullImageTitle)
        val btnCloseFull = view.findViewById<ImageView>(R.id.btnCloseFull)

        btnCloseFull.setOnClickListener {
            dismiss()
        }

        if (!imageTitle.isNullOrBlank()) {
            tvFullImageTitle.text = imageTitle
        } else {
            tvFullImageTitle.text = "🔍 TOÀN CẢNH BỨC ẢNH"
        }

        if (!imageUrl.isNullOrBlank()) {
            Glide.with(this)
                .load(imageUrl)
                .fitCenter()
                .diskCacheStrategy(DiskCacheStrategy.ALL)
                .placeholder(R.drawable.ic_temple)
                .into(ivFullImage)
        }
    }
}
