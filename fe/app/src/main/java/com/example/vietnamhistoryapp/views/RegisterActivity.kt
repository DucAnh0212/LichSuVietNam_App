package com.example.vietnamhistoryapp.views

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
import com.example.vietnamhistoryapp.R
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.model.RegisterRequest
import com.example.vietnamhistoryapp.data.pref.ThemeManager
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.launch
import retrofit2.HttpException

class RegisterActivity : AppCompatActivity() {

    private lateinit var etUsername: TextInputEditText
    private lateinit var etEmail: TextInputEditText
    private lateinit var etPassword: TextInputEditText
    private lateinit var etConfirmPassword: TextInputEditText
    private lateinit var btnRegister: androidx.appcompat.widget.AppCompatButton
    private lateinit var tvLoginRedirect: TextView
    private lateinit var progressBarLoading: ProgressBar

    override fun onCreate(savedInstanceState: Bundle?) {
        ThemeManager.applySavedTheme(this)
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContentView(R.layout.activity_register)

        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.mainLayout)) { v, insets ->
            val systemBars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            v.setPadding(systemBars.left, systemBars.top, systemBars.right, systemBars.bottom)
            insets
        }

        initViews()
    }

    private fun initViews() {
        etUsername = findViewById(R.id.etUsername)
        etEmail = findViewById(R.id.etEmail)
        etPassword = findViewById(R.id.etPassword)
        etConfirmPassword = findViewById(R.id.etConfirmPassword)
        btnRegister = findViewById(R.id.btnRegister)
        tvLoginRedirect = findViewById(R.id.tvLoginRedirect)
        progressBarLoading = findViewById(R.id.progressBarLoading)

        btnRegister.setOnClickListener {
            handleRegister()
        }

        tvLoginRedirect.setOnClickListener {
            finish()
        }
    }

    private fun handleRegister() {
        val username = etUsername.text.toString().trim()
        val email = etEmail.text.toString().trim()
        val password = etPassword.text.toString().trim()
        val confirmPassword = etConfirmPassword.text.toString().trim()

        if (username.isEmpty() || email.isEmpty() || password.isEmpty() || confirmPassword.isEmpty()) {
            Toast.makeText(this, "Vui lòng nhập đầy đủ thông tin!", Toast.LENGTH_SHORT).show()
            return
        }

        if (password != confirmPassword) {
            Toast.makeText(this, "Mật khẩu nhập lại không khớp!", Toast.LENGTH_SHORT).show()
            return
        }

        setLoadingState(true)

        lifecycleScope.launch {
            try {
                val request = RegisterRequest(
                    username = username,
                    email = email,
                    password = password,
                    ho_ten = username
                )
                val response = RetrofitClient.authApi.register(request)
                setLoadingState(false)

                if (!response.access_token.isNullOrEmpty()) {
                    val sessionManager = com.example.vietnamhistoryapp.data.pref.SessionManager(this@RegisterActivity)
                    sessionManager.saveUser(
                        userId = response.user_id,
                        username = response.username,
                        email = email,
                        hoTen = response.ho_ten,
                        role = response.role,
                        accessToken = response.access_token,
                        refreshToken = response.refresh_token
                    )
                }

                Toast.makeText(this@RegisterActivity, "Đăng ký tài khoản thành công!", Toast.LENGTH_SHORT).show()
                finish()
            } catch (e: HttpException) {
                setLoadingState(false)
                Log.e("RegisterActivity", "HTTP Error: ${e.code()}", e)
                val errorMsg = when (e.code()) {
                    400 -> "Tên tài khoản hoặc email đã tồn tại!"
                    422 -> "Dữ liệu đăng ký không hợp lệ, vui lòng kiểm tra lại!"
                    else -> "Lỗi đăng ký: ${e.message()}"
                }
                Toast.makeText(this@RegisterActivity, errorMsg, Toast.LENGTH_LONG).show()
            } catch (e: Exception) {
                setLoadingState(false)
                Log.e("RegisterActivity", "Network Exception", e)
                Toast.makeText(this@RegisterActivity, "Lỗi kết nối máy chủ (Server Render đang khởi động, vui lòng thử lại)", Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun setLoadingState(isLoading: Boolean) {
        progressBarLoading.visibility = if (isLoading) View.VISIBLE else View.GONE
        btnRegister.isEnabled = !isLoading
    }
}
