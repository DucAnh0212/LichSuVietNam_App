package com.example.vietnamhistoryapp.ui

import android.graphics.Color
import android.os.Bundle
import android.util.Log
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.local.OfflineDatabaseHelper
import com.example.vietnamhistoryapp.data.model.QuestionDto
import com.example.vietnamhistoryapp.data.model.QuizResultCreateRequest
import com.example.vietnamhistoryapp.data.pref.SessionManager
import com.google.android.material.bottomnavigation.BottomNavigationView
import kotlinx.coroutines.launch

class ChallengeFragment : Fragment() {

    private lateinit var tvTotalAttempts: TextView
    private lateinit var tvAverageScore: TextView
    private lateinit var tvBestScore: TextView
    private lateinit var btnStartQuiz: Button
    private lateinit var btnStartAllQuiz: Button
    private lateinit var progressBarQuiz: ProgressBar

    private lateinit var cardQuestion: View
    private lateinit var tvQuestionNumber: TextView
    private lateinit var tvQuestionText: TextView
    private lateinit var btnOptionA: Button
    private lateinit var btnOptionB: Button
    private lateinit var btnOptionC: Button
    private lateinit var btnOptionD: Button

    private lateinit var layoutExplanation: LinearLayout
    private lateinit var tvExplanationResult: TextView
    private lateinit var tvExplanationText: TextView
    private lateinit var btnNextQuestion: Button

    private lateinit var sessionManager: SessionManager

    private var questionList: List<QuestionDto> = emptyList()
    private var currentQuestionIndex = 0
    private var correctCount = 0
    private var selectedOption: String? = null
    private var isAnsweredCurrent = false

    override fun onCreateView(
        inflater: LayoutInflater, container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        return inflater.inflate(R.layout.fragment_challenge, container, false)
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        sessionManager = SessionManager(requireContext())
        initViews(view)
        loadUserSummary()
    }

    private fun initViews(view: View) {
        val btnBack = view.findViewById<ImageView>(R.id.btnBack)
        btnBack.setOnClickListener {
            requireActivity().findViewById<BottomNavigationView>(R.id.bottom_nav)?.selectedItemId = R.id.nav_home
        }

        tvTotalAttempts = view.findViewById(R.id.tvTotalAttempts)
        tvAverageScore = view.findViewById(R.id.tvAverageScore)
        tvBestScore = view.findViewById(R.id.tvBestScore)
        btnStartQuiz = view.findViewById(R.id.btnStartQuiz)
        btnStartAllQuiz = view.findViewById(R.id.btnStartAllQuiz)
        progressBarQuiz = view.findViewById(R.id.progressBarQuiz)

        cardQuestion = view.findViewById(R.id.cardQuestion)
        tvQuestionNumber = view.findViewById(R.id.tvQuestionNumber)
        tvQuestionText = view.findViewById(R.id.tvQuestionText)
        btnOptionA = view.findViewById(R.id.btnOptionA)
        btnOptionB = view.findViewById(R.id.btnOptionB)
        btnOptionC = view.findViewById(R.id.btnOptionC)
        btnOptionD = view.findViewById(R.id.btnOptionD)

        layoutExplanation = view.findViewById(R.id.layoutExplanation)
        tvExplanationResult = view.findViewById(R.id.tvExplanationResult)
        tvExplanationText = view.findViewById(R.id.tvExplanationText)
        btnNextQuestion = view.findViewById(R.id.btnNextQuestion)

        // Mode 1: Ôn tập ngẫu nhiên 10 câu
        btnStartQuiz.setOnClickListener {
            startQuizMode(isRandom = true)
        }

        // Mode 2: Ôn tập toàn bộ câu hỏi
        btnStartAllQuiz.setOnClickListener {
            startQuizMode(isRandom = false)
        }

        btnOptionA.setOnClickListener { checkAnswer("A") }
        btnOptionB.setOnClickListener { checkAnswer("B") }
        btnOptionC.setOnClickListener { checkAnswer("C") }
        btnOptionD.setOnClickListener { checkAnswer("D") }

        btnNextQuestion.setOnClickListener {
            goToNextQuestion()
        }
    }

    private fun loadUserSummary() {
        val userId = sessionManager.getUserId() ?: return
        lifecycleScope.launch {
            try {
                val summary = RetrofitClient.quizCommentApi.getUserQuizSummary(userId)
                tvTotalAttempts.text = "${summary.totalAttempts}"
                tvAverageScore.text = String.format("%.0f%%", summary.averagePercentage)
                tvBestScore.text = String.format("%.0f%%", summary.bestPercentage)
            } catch (e: Exception) {
                Log.e("ChallengeFrag", "Error loading user summary", e)
            }
        }
    }

    private fun startQuizMode(isRandom: Boolean) {
        progressBarQuiz.visibility = View.VISIBLE
        cardQuestion.visibility = View.GONE
        btnStartQuiz.isEnabled = false
        btnStartAllQuiz.isEnabled = false

        lifecycleScope.launch {
            try {
                val response = if (isRandom) {
                    RetrofitClient.quizCommentApi.getRandomReviewQuestions(limit = 10)
                } else {
                    RetrofitClient.quizCommentApi.getAllReviewQuestions()
                }

                questionList = response.questions
                progressBarQuiz.visibility = View.GONE
                btnStartQuiz.isEnabled = true
                btnStartAllQuiz.isEnabled = true

                if (questionList.isEmpty()) {
                    Toast.makeText(requireContext(), "Không có câu hỏi ôn tập", Toast.LENGTH_SHORT).show()
                    return@launch
                }

                currentQuestionIndex = 0
                correctCount = 0
                cardQuestion.visibility = View.VISIBLE
                displayQuestion(currentQuestionIndex)
            } catch (e: Exception) {
                progressBarQuiz.visibility = View.GONE
                btnStartQuiz.isEnabled = true
                btnStartAllQuiz.isEnabled = true
                Log.e("ChallengeFrag", "Error getting review questions online, fallback to Offline DB", e)
                questionList = OfflineDatabaseHelper(requireContext()).getOfflineReviewQuestions(if (isRandom) 10 else null)
                if (questionList.isNotEmpty()) {
                    currentQuestionIndex = 0
                    correctCount = 0
                    cardQuestion.visibility = View.VISIBLE
                    displayQuestion(currentQuestionIndex)
                    Toast.makeText(requireContext(), "Đang làm bài Ôn tập Ngoại tuyến (Offline)", Toast.LENGTH_SHORT).show()
                } else {
                    Toast.makeText(requireContext(), "Không thể tải câu hỏi lúc này, vui lòng thử lại sau.", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    private fun displayQuestion(index: Int) {
        if (index >= questionList.size) {
            finishQuiz()
            return
        }

        val question = questionList[index]
        isAnsweredCurrent = false
        selectedOption = null

        tvQuestionNumber.text = "Câu ${index + 1}/${questionList.size}"
        tvQuestionText.text = question.cauHoi

        btnOptionA.text = "A. ${question.dapAnA}"
        btnOptionB.text = "B. ${question.dapAnB}"
        btnOptionC.text = "C. ${question.dapAnC}"
        btnOptionD.text = "D. ${question.dapAnD}"

        resetOptionButtonStyles()
        layoutExplanation.visibility = View.GONE
        btnNextQuestion.visibility = View.GONE
    }

    private fun resetOptionButtonStyles() {
        val normalBg = R.drawable.bg_search_bar
        btnOptionA.setBackgroundResource(normalBg)
        btnOptionB.setBackgroundResource(normalBg)
        btnOptionC.setBackgroundResource(normalBg)
        btnOptionD.setBackgroundResource(normalBg)

        btnOptionA.isEnabled = true
        btnOptionB.isEnabled = true
        btnOptionC.isEnabled = true
        btnOptionD.isEnabled = true
    }

    private fun checkAnswer(option: String) {
        if (isAnsweredCurrent) return
        isAnsweredCurrent = true
        selectedOption = option

        val question = questionList[currentQuestionIndex]
        val isCorrect = option.equals(question.dapAnDung, ignoreCase = true)

        if (isCorrect) {
            correctCount++
            tvExplanationResult.text = "CHÍNH XÁC!"
            tvExplanationResult.setTextColor(Color.parseColor("#10B981"))
        } else {
            tvExplanationResult.text = "CHƯA CHÍNH XÁC! (Đáp án đúng: ${question.dapAnDung})"
            tvExplanationResult.setTextColor(Color.parseColor("#EF4444"))
        }

        val greenBg = R.drawable.bg_badge_gold
        val redBg = R.drawable.bg_badge_red

        when (option) {
            "A" -> btnOptionA.setBackgroundResource(if (isCorrect) greenBg else redBg)
            "B" -> btnOptionB.setBackgroundResource(if (isCorrect) greenBg else redBg)
            "C" -> btnOptionC.setBackgroundResource(if (isCorrect) greenBg else redBg)
            "D" -> btnOptionD.setBackgroundResource(if (isCorrect) greenBg else redBg)
        }

        if (!isCorrect) {
            when (question.dapAnDung.uppercase()) {
                "A" -> btnOptionA.setBackgroundResource(greenBg)
                "B" -> btnOptionB.setBackgroundResource(greenBg)
                "C" -> btnOptionC.setBackgroundResource(greenBg)
                "D" -> btnOptionD.setBackgroundResource(greenBg)
            }
        }

        btnOptionA.isEnabled = false
        btnOptionB.isEnabled = false
        btnOptionC.isEnabled = false
        btnOptionD.isEnabled = false

        tvExplanationText.text = question.giaiThich ?: "Không có giải thích chi tiết."
        layoutExplanation.visibility = View.VISIBLE
        btnNextQuestion.visibility = View.VISIBLE
    }

    private fun goToNextQuestion() {
        currentQuestionIndex++
        displayQuestion(currentQuestionIndex)
    }

    private fun finishQuiz() {
        cardQuestion.visibility = View.GONE
        val total = questionList.size
        val percentage = (correctCount.toDouble() / total) * 100.0
        val msg = "Hoàn thành! Đúng $correctCount/$total câu (${String.format("%.0f%%", percentage)})"
        Toast.makeText(requireContext(), msg, Toast.LENGTH_LONG).show()

        // Submit quiz result to Backend
        val userId = sessionManager.getUserId() ?: "ANONYMOUS_USER"
        lifecycleScope.launch {
            try {
                val request = QuizResultCreateRequest(
                    idUser = userId,
                    idSukien = null,
                    loaiQuiz = "ON_TAP",
                    diemSo = correctCount,
                    tongSoCau = total,
                    danhGia = if (percentage >= 80) "Xuất sắc" else "Cần cố gắng thêm"
                )
                RetrofitClient.quizCommentApi.saveQuizResult(request)
                loadUserSummary()
            } catch (e: Exception) {
                Log.e("ChallengeFrag", "Error saving quiz result", e)
            }
        }
    }
}
