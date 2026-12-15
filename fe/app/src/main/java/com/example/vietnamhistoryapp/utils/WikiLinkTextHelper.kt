package com.example.vietnamhistoryapp.utils

import android.graphics.Typeface
import android.text.SpannableStringBuilder
import android.text.TextPaint
import android.text.method.LinkMovementMethod
import android.text.style.ClickableSpan
import android.text.style.URLSpan
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.core.text.HtmlCompat
import com.bumptech.glide.Glide
import com.bumptech.glide.load.engine.DiskCacheStrategy
import com.example.vietnamhistoryapp.R
import com.google.android.material.card.MaterialCardView

object WikiLinkTextHelper {

    data class ArticleSection(
        val title: String,
        val body: String,
        val imageCount: Int
    )

    fun renderArticleAsAccordionSections(
        container: LinearLayout,
        rawText: String?,
        onLinkClick: (eventId: Int, url: String) -> Unit,
        onImageClick: (imageUrl: String, caption: String) -> Unit,
        textSizeSp: Float = 15f
    ) {
        container.removeAllViews()
        if (rawText.isNullOrBlank()) return

        val context = container.context
        val density = context.resources.displayMetrics.density

        val imageRegex = Regex("\\[\\[IMAGE:.*?\\]\\]")
        val headerRegex = Regex("(?m)^\\s*(?:<a\\s+href=[\"'].*?[\"']>)?\\s*={2,6}\\s*(.*?)\\s*={2,6}\\s*(?:</a>)?\\s*$")
        val matches = headerRegex.findAll(rawText).toList()

        val sections = mutableListOf<ArticleSection>()

        if (matches.isEmpty()) {
            val imgCount = imageRegex.findAll(rawText).count()
            sections.add(ArticleSection("Tổng quan", rawText, imgCount))
        } else {
            var lastIndex = 0
            var currentTitle = "Tổng quan"

            for (match in matches) {
                val matchStart = match.range.first
                val matchEnd = match.range.last + 1
                val bodyPart = rawText.substring(lastIndex, matchStart).trim()
                if (bodyPart.isNotEmpty() || sections.isEmpty()) {
                    val imgCount = imageRegex.findAll(bodyPart).count()
                    sections.add(ArticleSection(currentTitle, bodyPart, imgCount))
                }
                currentTitle = match.groupValues[1].trim()
                    .replace(Regex("<[^>]*>"), "")
                    .replace("=", "")
                    .trim()
                if (currentTitle.isEmpty()) currentTitle = "Mục thông tin"
                lastIndex = matchEnd
            }

            if (lastIndex < rawText.length) {
                val tailPart = rawText.substring(lastIndex).trim()
                if (tailPart.isNotEmpty()) {
                    val imgCount = imageRegex.findAll(tailPart).count()
                    sections.add(ArticleSection(currentTitle, tailPart, imgCount))
                }
            }
        }

        for ((index, section) in sections.withIndex()) {
            if (section.body.isBlank()) continue

            var isRendered = (index == 0)

            val accordionCard = MaterialCardView(context).apply {
                val cardParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply {
                    topMargin = (8 * density).toInt()
                    bottomMargin = (8 * density).toInt()
                }
                layoutParams = cardParams
                radius = 12f * density
                cardElevation = 2f * density
                setCardBackgroundColor(ContextCompat.getColor(context, R.color.app_card))
                setStrokeColor(ContextCompat.getColor(context, R.color.app_stroke))
                strokeWidth = (1 * density).toInt()
            }

            val cardRootLayout = LinearLayout(context).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
                orientation = LinearLayout.VERTICAL
            }

            val headerBar = LinearLayout(context).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(
                    (14 * density).toInt(),
                    (12 * density).toInt(),
                    (14 * density).toInt(),
                    (12 * density).toInt()
                )
                isClickable = true
                isFocusable = true
                setBackgroundResource(R.drawable.bg_search_bar)
            }

            val tvTitle = TextView(context).apply {
                layoutParams = LinearLayout.LayoutParams(
                    0,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    1f
                )
                text = section.title
                setTextColor(ContextCompat.getColor(context, R.color.app_accent))
                textSize = 14f
                setTypeface(Typeface.SERIF, Typeface.BOLD)
            }

            val tvArrow = TextView(context).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
                text = if (index == 0) "▾" else "▸"
                setTextColor(ContextCompat.getColor(context, R.color.app_accent))
                textSize = 16f
                setTypeface(null, Typeface.BOLD)
            }

            headerBar.addView(tvTitle)
            headerBar.addView(tvArrow)
            cardRootLayout.addView(headerBar)

            val sectionContentLayout = LinearLayout(context).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
                orientation = LinearLayout.VERTICAL
                setPadding(
                    (14 * density).toInt(),
                    (10 * density).toInt(),
                    (14 * density).toInt(),
                    (12 * density).toInt()
                )
                visibility = if (index == 0) View.VISIBLE else View.GONE
            }

            if (isRendered) {
                renderArticleWithInlineImages(
                    container = sectionContentLayout,
                    rawText = section.body,
                    onLinkClick = onLinkClick,
                    onImageClick = onImageClick,
                    textSizeSp = textSizeSp
                )
            }

            cardRootLayout.addView(sectionContentLayout)

            headerBar.setOnClickListener {
                if (sectionContentLayout.visibility == View.VISIBLE) {
                    sectionContentLayout.visibility = View.GONE
                    tvArrow.text = "▸"
                } else {
                    if (!isRendered) {
                        renderArticleWithInlineImages(
                            container = sectionContentLayout,
                            rawText = section.body,
                            onLinkClick = onLinkClick,
                            onImageClick = onImageClick,
                            textSizeSp = textSizeSp
                        )
                        isRendered = true
                    }
                    sectionContentLayout.visibility = View.VISIBLE
                    tvArrow.text = "▾"
                }
            }

            accordionCard.addView(cardRootLayout)
            container.addView(accordionCard)
        }
    }

    fun renderArticleWithInlineImages(
        container: LinearLayout,
        rawText: String?,
        onLinkClick: (eventId: Int, url: String) -> Unit,
        onImageClick: (imageUrl: String, caption: String) -> Unit,
        textSizeSp: Float = 15f
    ) {
        container.removeAllViews()
        if (rawText.isNullOrBlank()) return

        val context = container.context
        val density = context.resources.displayMetrics.density

        // Regex tìm các thẻ neo [[IMAGE:url|caption]] hoặc [[IMAGE:url]]
        val imageRegex = Regex("\\[\\[IMAGE:(.*?)\\]\\]")
        val matches = imageRegex.findAll(rawText).toList()

        if (matches.isEmpty()) {
            val tv = TextView(context).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
                setTextColor(ContextCompat.getColor(context, R.color.app_text_primary))
                textSize = textSizeSp
                setLineSpacing(6f * density, 1f)
            }
            setupWikiClickableText(tv, rawText, onLinkClick)
            container.addView(tv)
            return
        }

        var lastIndex = 0

        for (match in matches) {
            val start = match.range.first
            val end = match.range.last + 1

            // 1. Đoạn văn bản nằm trước thẻ ảnh
            val textSegment = rawText.substring(lastIndex, start)
            if (textSegment.trim().isNotEmpty()) {
                val tv = TextView(context).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    )
                    setTextColor(ContextCompat.getColor(context, R.color.app_text_primary))
                    textSize = textSizeSp
                    setLineSpacing(6f * density, 1f)
                }
                setupWikiClickableText(tv, textSegment, onLinkClick)
                container.addView(tv)
            }

            // 2. Khối ảnh minh họa [[IMAGE:url|caption]]
            val imageContent = match.groupValues[1]
            val parts = imageContent.split("|")
            val imageUrl = parts.getOrNull(0)?.trim().orEmpty()
            val caption = if (parts.size > 1) parts[1].trim() else ""

            if (imageUrl.isNotEmpty()) {
                val cardView = MaterialCardView(context).apply {
                    val cardParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply {
                        topMargin = (12 * density).toInt()
                        bottomMargin = (12 * density).toInt()
                    }
                    layoutParams = cardParams
                    radius = 12f * density
                    cardElevation = 3f * density
                    setCardBackgroundColor(ContextCompat.getColor(context, R.color.app_card))
                    setStrokeColor(ContextCompat.getColor(context, R.color.app_stroke))
                    strokeWidth = (1 * density).toInt()
                }

                val cardContentLayout = LinearLayout(context).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    )
                    orientation = LinearLayout.VERTICAL
                }

                val imageView = ImageView(context).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        (220 * density).toInt()
                    )
                    scaleType = ImageView.ScaleType.CENTER_CROP
                    contentDescription = if (caption.isNotEmpty()) caption else "Ảnh minh họa bài viết"
                }

                Glide.with(context)
                    .load(imageUrl)
                    .thumbnail(0.25f)
                    .dontAnimate()
                    .centerCrop()
                    .diskCacheStrategy(DiskCacheStrategy.ALL)
                    .placeholder(R.drawable.ic_temple)
                    .into(imageView)

                cardContentLayout.addView(imageView)

                if (caption.isNotEmpty()) {
                    val tvCaption = TextView(context).apply {
                        layoutParams = LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.MATCH_PARENT,
                            LinearLayout.LayoutParams.WRAP_CONTENT
                        )
                        setPadding(
                            (12 * density).toInt(),
                            (8 * density).toInt(),
                            (12 * density).toInt(),
                            (8 * density).toInt()
                        )
                        text = caption
                        setTextColor(ContextCompat.getColor(context, R.color.app_text_secondary))
                        textSize = 12f
                        gravity = Gravity.CENTER
                        setTypeface(null, Typeface.ITALIC)
                    }
                    cardContentLayout.addView(tvCaption)
                }

                cardView.addView(cardContentLayout)

                cardView.setOnClickListener {
                    onImageClick(imageUrl, caption)
                }

                container.addView(cardView)
            }

            lastIndex = end
        }

        // 3. Đoạn văn bản còn lại phía sau ảnh cuối cùng
        if (lastIndex < rawText.length) {
            val textSegment = rawText.substring(lastIndex)
            if (textSegment.trim().isNotEmpty()) {
                val tv = TextView(context).apply {
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    )
                    setTextColor(ContextCompat.getColor(context, R.color.app_text_primary))
                    textSize = textSizeSp
                    setLineSpacing(6f * density, 1f)
                }
                setupWikiClickableText(tv, textSegment, onLinkClick)
                container.addView(tv)
            }
        }
    }

    fun setupWikiClickableText(
        textView: TextView,
        rawHtmlText: String?,
        onLinkClick: (eventId: Int, url: String) -> Unit
    ) {
        if (rawHtmlText.isNullOrBlank()) {
            textView.text = ""
            return
        }

        val cleanedHtml = cleanWikiMarkdown(rawHtmlText)

        val spanned = HtmlCompat.fromHtml(cleanedHtml, HtmlCompat.FROM_HTML_MODE_LEGACY)
        val spannableBuilder = SpannableStringBuilder(spanned)
        val urlSpans = spannableBuilder.getSpans(0, spannableBuilder.length, URLSpan::class.java)

        for (urlSpan in urlSpans) {
            val start = spannableBuilder.getSpanStart(urlSpan)
            val end = spannableBuilder.getSpanEnd(urlSpan)
            val flags = spannableBuilder.getSpanFlags(urlSpan)
            val url = urlSpan.url ?: ""

            val eventId = extractEventIdFromUrl(url)

            val customClickableSpan = object : ClickableSpan() {
                override fun onClick(widget: View) {
                    onLinkClick(eventId, url)
                }

                override fun updateDrawState(ds: TextPaint) {
                    super.updateDrawState(ds)
                    ds.color = ContextCompat.getColor(textView.context, R.color.app_accent)
                    ds.isUnderlineText = true
                    ds.isFakeBoldText = true
                }
            }

            spannableBuilder.removeSpan(urlSpan)
            spannableBuilder.setSpan(customClickableSpan, start, end, flags)
        }

        textView.text = spannableBuilder
        textView.movementMethod = LinkMovementMethod.getInstance()
    }

    fun cleanWikiMarkdown(raw: String?): String {
        if (raw.isNullOrBlank()) return ""

        // 1. Giải mã các ký tự HTML escaped
        var processed = raw
            .replace("&quot;", "\"")
            .replace("&gt;", ">")
            .replace("&lt;", "<")

        // Sửa các trường hợp dính href="event://123">Text nhưng thiếu <a
        processed = processed.replace(
            Regex("(?<!<a\\s)(?<!<a\\s{1,5})href=[\"']?(event://\\d+)[\"']?\\s*>([^\"'<\\n.]+)", RegexOption.IGNORE_CASE)
        ) { match ->
            val linkUrl = match.groupValues[1]
            val linkText = match.groupValues[2].trim()
            if (linkText.isNotEmpty()) "<a href=\"$linkUrl\">$linkText</a>" else match.value
        }

        // 2. Tạm mask toàn bộ thẻ <a href="...">...</a> hợp lệ thành placeholder
        val linkMap = mutableMapOf<String, String>()
        var placeholderIndex = 0
        val validLinkRegex = Regex("<a\\s+href=[\"'][^\"']+[\"']>([\\s\\S]*?)</a>", RegexOption.IGNORE_CASE)

        var masked = validLinkRegex.replace(processed) { match ->
            val key = "___VALID_LINK_${placeholderIndex++}___"
            linkMap[key] = match.value
            key
        }

        // Làm sạch rác trơ trọi (chỉ chạy trên phần không phải link hợp lệ)
        masked = masked.replace(Regex("[\"']?event://\\d+[\"']?\\s*>", RegexOption.IGNORE_CASE), "")

        // 3. Sửa regex tiêu đề MediaWiki (chỉ 2..6 dấu = ở đầu/cuối dòng)
        val headerRegex = Regex("(?m)^\\s*={2,6}\\s*(.+?)\\s*={2,6}\\s*$")
        masked = headerRegex.replace(masked) { match ->
            val headerText = match.groupValues[1].trim()
            if (headerText.isNotEmpty()) "<br/><br/><b>$headerText</b><br/>" else ""
        }

        // Xóa các dòng đứng trơ trọi chỉ chứa ={2,6}
        masked = masked.replace(Regex("(?m)^\\s*={2,6}\\s*$"), "")

        // 4. Gỡ ngoặc wiki [[Tên]] hoặc [[[Tên]] (giữ lại [[IMAGE:...]])
        val wikiBracketRegex = Regex("\\[{2,3}(?!IMAGE:)([^\\]]+)\\]{2,3}")
        masked = wikiBracketRegex.replace(masked, "$1")

        // 5. Khôi phục lại các thẻ <a> hợp lệ từ placeholder
        for ((key, originalLink) in linkMap) {
            masked = masked.replace(key, originalLink)
        }

        // 6. Xử lý xuống dòng: chuyển \n thành <br/> và thu gọn <br/> thừa
        masked = masked.replace("\r\n", "\n").replace("\r", "\n")
        masked = masked.replace("\n", "<br/>")
        masked = masked.replace(Regex("(<br/>\\s*){3,}"), "<br/><br/>")

        return masked.trim()
    }

    fun extractEventIdFromUrl(url: String): Int {
        if (url.startsWith("event://") || url.contains("/events/")) {
            val regex = Regex("(\\d+)")
            val match = regex.find(url)
            return match?.value?.toIntOrNull() ?: -1
        }
        return -1
    }
}