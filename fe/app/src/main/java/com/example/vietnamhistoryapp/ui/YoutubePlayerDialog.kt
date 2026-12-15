package com.example.vietnamhistoryapp.ui

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.ImageView
import android.widget.TextView
import android.widget.Toast
import androidx.fragment.app.DialogFragment
import com.example.vietnamhistoryapp.R

class YoutubePlayerDialog : DialogFragment() {

    private var videoId: String? = null
    private var videoTitle: String? = null
    private var youtubeUrl: String? = null

    private var webView: WebView? = null

    companion object {
        private const val ARG_VIDEO_ID = "ARG_VIDEO_ID"
        private const val ARG_VIDEO_TITLE = "ARG_VIDEO_TITLE"
        private const val ARG_YOUTUBE_URL = "ARG_YOUTUBE_URL"

        fun newInstance(videoId: String, videoTitle: String? = null, youtubeUrl: String? = null): YoutubePlayerDialog {
            val fragment = YoutubePlayerDialog()
            val args = Bundle().apply {
                putString(ARG_VIDEO_ID, videoId)
                putString(ARG_VIDEO_TITLE, videoTitle)
                putString(ARG_YOUTUBE_URL, youtubeUrl)
            }
            fragment.arguments = args
            return fragment
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setStyle(STYLE_NORMAL, android.R.style.Theme_Black_NoTitleBar_Fullscreen)
        videoId = arguments?.getString(ARG_VIDEO_ID)
        videoTitle = arguments?.getString(ARG_VIDEO_TITLE)
        youtubeUrl = arguments?.getString(ARG_YOUTUBE_URL)
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        return inflater.inflate(R.layout.dialog_youtube_player, container, false)
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        val tvVideoTitle = view.findViewById<TextView>(R.id.tvVideoTitle)
        val btnCloseVideo = view.findViewById<ImageView>(R.id.btnCloseVideo)
        val btnOpenYoutubeApp = view.findViewById<View>(R.id.btnOpenYoutubeApp)
        webView = view.findViewById(R.id.wvYoutube)

        tvVideoTitle.text = if (!videoTitle.isNullOrBlank()) videoTitle else "PHÁT VIDEO TƯ LIỆU"

        btnCloseVideo.setOnClickListener { dismiss() }

        btnOpenYoutubeApp.setOnClickListener {
            val targetUrl = youtubeUrl ?: if (!videoId.isNullOrBlank()) "https://www.youtube.com/watch?v=$videoId" else null
            if (!targetUrl.isNullOrBlank()) {
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(targetUrl)))
                } catch (e: Exception) {
                    Log.e("YoutubePlayerDialog", "Error opening youtube app", e)
                    Toast.makeText(context, "Không thể mở liên kết video lúc này.", Toast.LENGTH_SHORT).show()
                }
            }
        }

        webView?.let { wv ->
            wv.settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                mediaPlaybackRequiresUserGesture = false
                loadWithOverviewMode = true
                useWideViewPort = true
                allowFileAccess = true
                allowContentAccess = true
                userAgentString = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
                    mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
                }
            }

            wv.webChromeClient = WebChromeClient()
            wv.webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView?, url: String?) {
                    super.onPageFinished(view, url)
                    view?.evaluateJavascript(
                        """
                        (function() {
                            var style = document.createElement('style');
                            style.innerHTML = 'ytm-mobile-topbar-renderer, ytm-WatchMetadataRenderer, ytm-item-section-renderer, ytm-comment-section-renderer, .related-chips-slot-wrapper { display: none !important; } body { background-color: #000 !important; overflow: hidden !important; }';
                            document.head.appendChild(style);
                        })();
                        """.trimIndent(),
                        null
                    )
                }

                override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                    val url = request?.url?.toString() ?: return false
                    if (url.startsWith("intent:") || url.startsWith("vnd.youtube:")) {
                        try {
                            val vId = videoId ?: ""
                            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/watch?v=$vId")))
                        } catch (_: Exception) {}
                        return true
                    }
                    return false
                }
            }

            if (!videoId.isNullOrBlank()) {
                val vId = videoId!!
                wv.loadUrl("https://m.youtube.com/watch?v=$vId")
            }
        }
    }

    override fun onDestroyView() {
        webView?.let { wv ->
            wv.loadUrl("about:blank")
            wv.destroy()
        }
        webView = null
        super.onDestroyView()
    }
}
