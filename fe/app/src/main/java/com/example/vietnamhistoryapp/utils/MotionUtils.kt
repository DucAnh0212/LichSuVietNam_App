package com.example.vietnamhistoryapp.utils

import android.annotation.SuppressLint
import android.view.MotionEvent
import android.view.View
import android.view.animation.DecelerateInterpolator
import android.view.animation.OvershootInterpolator

object MotionUtils {

    /**
     * Hiệu ứng nhấn nảy nhẹ trên GPU (không nuốt sự kiện onClick).
     */
    @SuppressLint("ClickableViewAccessibility")
    fun View.applyPressBounce(downScale: Float = 0.96f) {
        setOnTouchListener { v, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    v.animate()
                        .scaleX(downScale)
                        .scaleY(downScale)
                        .setDuration(80L)
                        .setInterpolator(DecelerateInterpolator())
                        .start()
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    v.animate()
                        .scaleX(1f)
                        .scaleY(1f)
                        .setDuration(140L)
                        .setInterpolator(OvershootInterpolator(1.6f))
                        .start()
                }
            }
            false
        }
    }

    /**
     * Hiệu ứng bật nảy ngắn cho Bookmark / Badge khi thay đổi trạng thái.
     */
    fun View.playPopEffect(peakScale: Float = 1.22f) {
        animate().cancel()
        scaleX = 1f
        scaleY = 1f
        animate()
            .scaleX(peakScale)
            .scaleY(peakScale)
            .setDuration(110L)
            .setInterpolator(DecelerateInterpolator())
            .withEndAction {
                animate()
                    .scaleX(1f)
                    .scaleY(1f)
                    .setDuration(130L)
                    .setInterpolator(OvershootInterpolator(2f))
                    .start()
            }
            .start()
    }
}
