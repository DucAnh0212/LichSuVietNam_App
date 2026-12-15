package com.example.vietnamhistoryapp.views

import android.content.Intent
import android.os.Bundle
import android.util.Log
import android.view.View
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import com.example.vietnamhistoryapp.MainActivity
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.model.LoginRequest
import com.example.vietnamhistoryapp.data.pref.SessionManager
import com.example.vietnamhistoryapp.data.pref.ThemeManager
import com.example.vietnamhistoryapp.utils.MotionUtils.applyPressBounce
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.launch
import retrofit2.HttpException
import java.io.IOException

class LoginActivity : AppCompatActivity() {

    private lateinit var etEmail: TextInputEditText
    private lateinit var etPassword: TextInputEditText
    private lateinit var btnLogin: androidx.appcompat.widget.AppCompatButton
    private lateinit var tvSkip: TextView
    private lateinit var tvRegister: TextView
    private lateinit var progressBarLoading: ProgressBar

    private lateinit var sessionManager: SessionManager

    override fun onCreate(savedInstanceState: Bundle?) {
        ThemeManager.applySavedTheme(this)
        super.onCreate(savedInstanceState)

        val onboardPrefs = getSharedPreferences(OnboardingActivity.PREF_ONBOARDING, MODE_PRIVATE)
        if (onboardPrefs.getBoolean(OnboardingActivity.KEY_IS_FIRST_LAUNCH, true)) {
            startActivity(Intent(this, OnboardingActivity::class.java))
            finish()
            return
        }

        enableEdgeToEdge()
        setContentView(R.layout.activity_login)

        RetrofitClient.init(this)

        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.mainLayout)) { v, insets ->
            val systemBars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            v.setPadding(systemBars.left, systemBars.top, systemBars.right, systemBars.bottom)
            insets
        }

        sessionManager = SessionManager(this)

        initViews()
        checkAutoLoginSession()
    }

    private fun initViews() {
        etEmail = findViewById(R.id.etEmail)
        etPassword = findViewById(R.id.etPassword)
        btnLogin = findViewById(R.id.btnLogin)
        tvSkip = findViewById(R.id.tvSkip)
        tvRegister = findViewById(R.id.tvRegister)
        progressBarLoading = findViewById(R.id.progressBarLoading)

        btnLogin.applyPressBounce()
        btnLogin.setOnClickListener {
            handleLogin()
        }

        tvSkip.setOnClickListener {
            sessionManager.clearSession()
            com.example.vietnamhistoryapp.data.local.OfflineDatabaseHelper(this).clearGuestReadingProgress()
            Toast.makeText(this, "Vào ứng dụng với tư cách khách", Toast.LENGTH_SHORT).show()
            navigateToMain(userId = "GUEST", username = "Khách", isGuest = true)
        }

        tvRegister.setOnClickListener {
            val intent = Intent(this, RegisterActivity::class.java)
            startActivity(intent)
        }
    }

    private fun checkAutoLoginSession() {
        val savedUserId = sessionManager.getUserId()
        if (!savedUserId.isNullOrEmpty() && savedUserId != "GUEST") {
            val savedUsername = sessionManager.getUsername() ?: "Người dùng"
            val accessToken = sessionManager.getAccessToken()

            if (!accessToken.isNullOrEmpty()) {
                lifecycleScope.launch {
                    try {
                        val profile = RetrofitClient.authApi.getProfile()
                        sessionManager.saveUser(
                            userId = profile.userId,
                            username = profile.username,
                            email = profile.email,
                            hoTen = profile.hoTen,
                            role = profile.role
                        )
                        navigateToMain(profile.userId, profile.username, isGuest = false)
                    } catch (e: IOException) {
                        Log.w("LoginActivity", "Offline mode during auto-login check", e)
                        navigateToMain(savedUserId, savedUsername, isGuest = false)
                    } catch (e: HttpException) {
                        Log.e("LoginActivity", "Auth check failed with HTTP ${e.code()}", e)
                        if (e.code() == 401) {
                            sessionManager.clearSession()
                            Toast.makeText(this@LoginActivity, "Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại", Toast.LENGTH_SHORT).show()
                        } else {
                            navigateToMain(savedUserId, savedUsername, isGuest = false)
                        }
                    } catch (e: Exception) {
                        Log.e("LoginActivity", "Auto-login error", e)
                        navigateToMain(savedUserId, savedUsername, isGuest = false)
                    }
                }
            } else {
                navigateToMain(savedUserId, savedUsername, isGuest = false)
            }
        }
    }

    private fun handleLogin() {
        val emailText = etEmail.text.toString().trim()
        val passwordText = etPassword.text.toString().trim()

        if (emailText.isEmpty() || passwordText.isEmpty()) {
            Toast.makeText(this, "Vui lòng nhập đầy đủ thông tin!", Toast.LENGTH_SHORT).show()
            return
        }

        setLoadingState(true)

        lifecycleScope.launch {
            try {
                val request = LoginRequest(
                    username = emailText,
                    password = passwordText
                )
                val response = RetrofitClient.authApi.login(request)
                setLoadingState(false)

                sessionManager.saveUser(
                    userId = response.user_id,
                    username = response.username,
                    email = response.email,
                    hoTen = response.ho_ten,
                    role = response.role,
                    accessToken = response.access_token,
                    refreshToken = response.refresh_token
                )

                Toast.makeText(this@LoginActivity, "Đăng nhập thành công!", Toast.LENGTH_SHORT).show()
                navigateToMain(response.user_id, response.username, isGuest = false)
            } catch (e: HttpException) {
                setLoadingState(false)
                Log.e("LoginActivity", "HTTP Error: ${e.code()}", e)
                val errorMsg = when (e.code()) {
                    401 -> "Sai tên tài khoản hoặc mật khẩu!"
                    403 -> "Tài khoản tạm thời bị khóa!"
                    404 -> "Không tìm thấy tài khoản!"
                    else -> "Lỗi đăng nhập: ${e.message()}"
                }
                Toast.makeText(this@LoginActivity, errorMsg, Toast.LENGTH_LONG).show()
            } catch (e: Exception) {
                setLoadingState(false)
                Log.e("LoginActivity", "Network Exception", e)
                Toast.makeText(this@LoginActivity, "Lỗi kết nối máy chủ (Server Render đang khởi động, vui lòng thử lại)", Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun navigateToMain(userId: String, username: String, isGuest: Boolean) {
        val intent = Intent(this, MainActivity::class.java).apply {
            putExtra("USER_ID", userId)
            putExtra("USERNAME", username)
            putExtra("IS_GUEST", isGuest)
        }
        startActivity(intent)
        finish()
    }

    private fun setLoadingState(isLoading: Boolean) {
        progressBarLoading.visibility = if (isLoading) View.VISIBLE else View.GONE
        btnLogin.isEnabled = !isLoading
        tvSkip.isEnabled = !isLoading
        tvRegister.isEnabled = !isLoading
    }
}
