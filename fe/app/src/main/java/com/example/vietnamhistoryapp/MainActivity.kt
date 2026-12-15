package com.example.vietnamhistoryapp

import android.os.Bundle
import android.util.Log
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.example.vietnamhistoryapp.data.api.RetrofitClient
import com.example.vietnamhistoryapp.data.local.OfflineDatabaseHelper
import com.example.vietnamhistoryapp.data.pref.ThemeManager
import com.example.vietnamhistoryapp.ui.HomeFragment
import com.example.vietnamhistoryapp.ui.DiscoveryFragment
import com.example.vietnamhistoryapp.ui.ChallengeFragment
import com.example.vietnamhistoryapp.ui.FavoritesFragment
import com.example.vietnamhistoryapp.ui.ProfileFragment
import com.google.android.material.bottomnavigation.BottomNavigationView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class MainActivity : AppCompatActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        ThemeManager.applySavedTheme(this)
        super.onCreate(savedInstanceState)
        RetrofitClient.init(this)
        enableEdgeToEdge()
        setContentView(R.layout.activity_main)

        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.main)) { v, insets ->
            val systemBars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            v.setPadding(systemBars.left, systemBars.top, systemBars.right, systemBars.bottom)
            insets
        }

        val bottomNav = findViewById<BottomNavigationView>(R.id.bottom_nav)

        bottomNav.setOnItemSelectedListener { item ->
            when (item.itemId) {
                R.id.nav_home -> switchTab("tab_home") { HomeFragment() }
                R.id.nav_discovery -> switchTab("tab_discovery") { DiscoveryFragment() }
                R.id.nav_challenge -> switchTab("tab_challenge") { ChallengeFragment() }
                R.id.nav_favorites -> switchTab("tab_favorites") { FavoritesFragment() }
                R.id.nav_profile -> switchTab("tab_profile") { ProfileFragment() }
                else -> false
            }
        }

        // Mặc định vào Trang Chủ và tự động chạy đồng bộ gói Offline Pack ngầm từ Server
        if (savedInstanceState == null) {
            bottomNav.selectedItemId = R.id.nav_home
            syncOfflinePackInBackground()
        }
    }

    override fun onResume() {
        super.onResume()
        syncUnsyncedReadingProgress()
    }

    private fun syncOfflinePackInBackground() {
        lifecycleScope.launch(Dispatchers.IO) {
            // Đợi 4 giây để UI Trang chủ và API home/feed vẽ mượt hoàn toàn trước khi tải gói 978 bài
            delay(4000L)
            try {
                val prefs = getSharedPreferences("offline_sync_prefs", MODE_PRIVATE)
                val lastSyncMs = prefs.getLong("last_offline_sync_ms", 0L)
                val nowMs = System.currentTimeMillis()
                val sixHoursMs = 6L * 60L * 60L * 1000L
                val dbHelper = OfflineDatabaseHelper(this@MainActivity)

                val needSync = !dbHelper.hasOfflineEvents() || (nowMs - lastSyncMs > sixHoursMs)
                if (needSync) {
                    val pack = RetrofitClient.instance.getOfflineSyncPack()
                    dbHelper.saveOfflinePack(pack)
                    prefs.edit().putLong("last_offline_sync_ms", nowMs).apply()
                    Log.d("MainActivity", "Offline sync pack synced successfully with ${pack.events.size} events & ${pack.links.size} links")
                } else {
                    Log.d("MainActivity", "Skipped offline sync pack (synced within last 6 hours)")
                }
            } catch (e: Exception) {
                Log.w("MainActivity", "Could not sync offline pack (device may be offline)", e)
            }
            // Cũng tự động quét & đẩy các tiến trình đọc chưa sync (is_synced = 0)
            syncUnsyncedReadingProgress()
        }
    }

    private fun syncUnsyncedReadingProgress() {
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val dbHelper = OfflineDatabaseHelper(this@MainActivity)
                val unsyncedList = dbHelper.getUnsyncedReadingProgress()
                for (item in unsyncedList) {
                    try {
                        RetrofitClient.readingProgressApi.saveReadingProgress(item)
                        dbHelper.markReadingProgressSynced(item.idUser, item.idSukien)
                        Log.d("MainActivity", "Synced unsynced reading progress for user ${item.idUser}, event ${item.idSukien}")
                    } catch (e: Exception) {
                        Log.w("MainActivity", "Failed to sync reading progress for event ${item.idSukien}", e)
                    }
                }
            } catch (e: Exception) {
                Log.e("MainActivity", "Error in syncUnsyncedReadingProgress", e)
            }
        }
    }

    private fun switchTab(targetTag: String, factory: () -> Fragment): Boolean {
        val transaction = supportFragmentManager.beginTransaction()
            .setCustomAnimations(R.anim.fade_in_fast, R.anim.fade_out_fast)

        for (f in supportFragmentManager.fragments) {
            if (f != null && f.tag != targetTag && !f.isHidden) {
                transaction.hide(f)
            }
        }

        var targetFragment = supportFragmentManager.findFragmentByTag(targetTag)
        if (targetFragment == null) {
            targetFragment = factory()
            transaction.add(R.id.nav_host_fragment, targetFragment, targetTag)
        } else {
            transaction.show(targetFragment)
        }

        transaction.commit()
        return true
    }

    override fun dispatchTouchEvent(ev: android.view.MotionEvent): Boolean {
        if (ev.action == android.view.MotionEvent.ACTION_DOWN) {
            val focused = currentFocus
            if (focused is android.widget.EditText) {
                val rect = android.graphics.Rect()
                focused.getGlobalVisibleRect(rect)
                if (!rect.contains(ev.rawX.toInt(), ev.rawY.toInt())) {
                    focused.clearFocus()
                    val imm = getSystemService(INPUT_METHOD_SERVICE) as? android.view.inputmethod.InputMethodManager
                    imm?.hideSoftInputFromWindow(focused.windowToken, 0)
                }
            }
        }
        return super.dispatchTouchEvent(ev)
    }
}
