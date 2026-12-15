package com.example.vietnamhistoryapp.ui

import android.content.Intent
import android.os.Bundle
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.utils.DateFormatterUtils
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import kotlinx.coroutines.launch

class WikiPreviewBottomSheetDialog : BottomSheetDialogFragment() {

    private var eventId: Int = -1

    companion object {
        private const val ARG_EVENT_ID = "ARG_EVENT_ID"

        fun newInstance(eventId: Int): WikiPreviewBottomSheetDialog {
            val fragment = WikiPreviewBottomSheetDialog()
            val args = Bundle().apply {
                putInt(ARG_EVENT_ID, eventId)
            }
            fragment.arguments = args
            return fragment
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        eventId = arguments?.getInt(ARG_EVENT_ID, -1) ?: -1
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        return inflater.inflate(R.layout.dialog_wiki_preview, container, false)
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        val progressBar = view.findViewById<ProgressBar>(R.id.progressBarPreview)
        val layoutContent = view.findViewById<View>(R.id.layoutPreviewContent)
        val tvDateBadge = view.findViewById<TextView>(R.id.tvPreviewDateBadge)
        val tvTitle = view.findViewById<TextView>(R.id.tvPreviewTitle)
        val tvSummary = view.findViewById<TextView>(R.id.tvPreviewSummary)
        val btnReadFull = view.findViewById<Button>(R.id.btnReadFull)

        if (eventId == -1) {
            Toast.makeText(requireContext(), "Không tìm thấy thông tin sự kiện", Toast.LENGTH_SHORT).show()
            dismiss()
            return
        }

        progressBar.visibility = View.VISIBLE
        layoutContent.visibility = View.GONE

        lifecycleScope.launch {
            try {
                val detail = RetrofitClient.instance.getEventDetail(eventId)
                tvTitle.text = detail.ten_sukien ?: "Sự kiện liên kết"
                tvDateBadge.text = DateFormatterUtils.formatDate(detail.ngay_dien_ra, detail.thang_dien_ra, detail.nam_dien_ra)
                tvSummary.text = detail.noi_dung_tom_tat ?: "Không có mô tả xem trước."

                progressBar.visibility = View.GONE
                layoutContent.visibility = View.VISIBLE
            } catch (e: Exception) {
                progressBar.visibility = View.GONE
                Log.e("WikiPreviewDialog", "Error loading preview for event $eventId", e)
                Toast.makeText(requireContext(), "Không thể tải xem trước lúc này.", Toast.LENGTH_SHORT).show()
                dismiss()
            }
        }

        btnReadFull.setOnClickListener {
            dismiss()
            val intent = Intent(requireContext(), EventDetailActivity::class.java).apply {
                putExtra("EXTRA_EVENT_ID", eventId)
            }
            startActivity(intent)
        }
    }
}
