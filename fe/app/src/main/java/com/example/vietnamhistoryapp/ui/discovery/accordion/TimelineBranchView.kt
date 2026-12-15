package com.example.vietnamhistoryapp.ui.discovery.accordion

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.util.AttributeSet
import android.view.View
import androidx.core.content.ContextCompat
import com.example.vietnamhistoryapp.R

class TimelineBranchView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
    defStyleAttr: Int = 0
) : View(context, attrs, defStyleAttr) {

    var isFirstItem: Boolean = false
        set(value) { field = value; invalidate() }

    var isLastInBranch: Boolean = false
        set(value) { field = value; invalidate() }

    var isDirectUnderEra: Boolean = false
        set(value) { field = value; invalidate() }

    var isVeryLastInList: Boolean = false
        set(value) { field = value; invalidate() }

    var showBranchCurve: Boolean = true
        set(value) { field = value; invalidate() }

    var customNodeColor: Int? = null
        set(value) { field = value; invalidate() }

    private val density = resources.displayMetrics.density

    private fun dp(value: Float): Float = value * density

    private val accentColor = ContextCompat.getColor(context, R.color.app_accent)
    private val redColor = ContextCompat.getColor(context, R.color.history_red)

    private val linePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
    }

    private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.FILL
    }

    private val branchPath = Path()

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)

        val levelTag = (tag as? String) ?: "1"
        val midY = height / 2f
        val h = height.toFloat()

        val xEra = dp(12f)
        val xYear = dp(48f)

        when (levelTag) {
            "1" -> {
                // Era Level (Width = 26dp)
                val startY = if (isFirstItem) midY else 0f
                val endY = if (isLastInBranch) midY else h
                linePaint.color = accentColor
                linePaint.strokeWidth = dp(1.8f)
                linePaint.alpha = 175
                canvas.drawLine(xEra, startY, xEra, endY, linePaint)

                // Outer Halo Glow
                fillPaint.color = redColor
                fillPaint.alpha = 55
                canvas.drawCircle(xEra, midY, dp(10f), fillPaint)

                // Gold Stroke Ring
                fillPaint.color = accentColor
                fillPaint.alpha = 255
                canvas.drawCircle(xEra, midY, dp(6.5f), fillPaint)

                // Inner Era Color Core (theo mã màu loai_hinh)
                val coreColor = customNodeColor ?: redColor
                fillPaint.color = coreColor
                fillPaint.alpha = 255
                canvas.drawCircle(xEra, midY, dp(4.5f), fillPaint)
            }
            "2" -> {
                // Year Level (Width = 26dp)
                val curveStartY = midY - dp(16f)
                val eraEndY = if (isVeryLastInList) curveStartY else h
                linePaint.color = accentColor
                linePaint.strokeWidth = dp(1.5f)
                linePaint.alpha = 85
                canvas.drawLine(xEra, 0f, xEra, eraEndY, linePaint)

                // Curved Branch to Year Node
                linePaint.strokeWidth = dp(1.8f)
                linePaint.alpha = 175
                branchPath.reset()
                branchPath.moveTo(xEra, curveStartY)
                branchPath.quadTo(xEra, midY, width.toFloat(), midY)
                canvas.drawPath(branchPath, linePaint)
            }
            "3" -> {
                val curveStartY = midY - dp(14f)
                val eraEndY = if (isVeryLastInList) (if (showBranchCurve) curveStartY else 0f) else h
                linePaint.color = accentColor
                linePaint.strokeWidth = dp(1.5f)
                linePaint.alpha = 85
                if (eraEndY > 0f) {
                    canvas.drawLine(xEra, 0f, xEra, eraEndY, linePaint)
                }

                val endX = width.toFloat() - dp(4f)

                if (!showBranchCurve) {
                    // Chỉ giữ trục dọc (xEra ở trên và xYear nếu còn nhánh tiếp theo), bỏ nhánh cong gắn vào thẻ sự kiện
                    if (!isDirectUnderEra && !isLastInBranch) {
                        linePaint.strokeWidth = dp(1.6f)
                        linePaint.alpha = 135
                        canvas.drawLine(xYear, 0f, xYear, h, linePaint)
                    }
                    return
                }

                if (isDirectUnderEra) {
                    // Sự kiện 1-mốc nằm trực tiếp dưới Thời kỳ -> rẽ cong thẳng từ xEra sang Card
                    linePaint.strokeWidth = dp(1.8f)
                    linePaint.alpha = 175
                    branchPath.reset()
                    branchPath.moveTo(xEra, curveStartY)
                    branchPath.quadTo(xEra, midY, xEra + dp(16f), midY)
                    branchPath.lineTo(endX, midY)
                    canvas.drawPath(branchPath, linePaint)
                } else {
                    // Sự kiện nằm trong 1 Năm -> vẽ trục xYear + nhánh cong từ xYear
                    val yearEndY = if (isLastInBranch) curveStartY else h
                    linePaint.strokeWidth = dp(1.6f)
                    linePaint.alpha = 135
                    canvas.drawLine(xYear, 0f, xYear, yearEndY, linePaint)

                    linePaint.strokeWidth = dp(1.8f)
                    linePaint.alpha = 175
                    branchPath.reset()
                    branchPath.moveTo(xYear, curveStartY)
                    branchPath.quadTo(xYear, midY, endX, midY)
                    canvas.drawPath(branchPath, linePaint)
                }

                fillPaint.color = accentColor
                fillPaint.alpha = 255
                canvas.drawCircle(endX, midY, dp(2.5f), fillPaint)
            }
        }
    }
}