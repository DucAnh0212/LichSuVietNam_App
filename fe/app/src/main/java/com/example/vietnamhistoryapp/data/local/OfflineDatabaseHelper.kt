package com.example.vietnamhistoryapp.data.local

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.util.Log
import com.example.vietnamhistoryapp.data.model.CausalLinksDto
import com.example.vietnamhistoryapp.data.model.EraSimpleInfoDto
import com.example.vietnamhistoryapp.data.model.EventDetailResponse
import com.example.vietnamhistoryapp.data.model.EventItem
import com.example.vietnamhistoryapp.data.model.EventMediaDto
import com.example.vietnamhistoryapp.data.model.EventReadingProgressResponse
import com.example.vietnamhistoryapp.data.model.MonthData
import com.example.vietnamhistoryapp.data.model.OfflinePackResponse
import com.example.vietnamhistoryapp.data.model.QuestionDto
import com.example.vietnamhistoryapp.data.model.ReadingProgressRequest
import com.example.vietnamhistoryapp.data.model.RelatedEventNodeDto
import com.example.vietnamhistoryapp.data.model.SearchEventItemDto
import com.example.vietnamhistoryapp.data.model.StreamEventItem
import com.example.vietnamhistoryapp.data.model.YearDetailResponse

class OfflineDatabaseHelper(context: Context) :
    SQLiteOpenHelper(context, DATABASE_NAME, null, DATABASE_VERSION) {

    private val appContext = context.applicationContext

    companion object {
        private const val DATABASE_NAME = "vietnam_history_offline.db"
        private const val DATABASE_VERSION = 2

        private const val TABLE_ERAS = "eras"
        private const val TABLE_EVENTS = "events"
        private const val TABLE_LINKS = "links"
        private const val TABLE_READING_PROGRESS = "reading_progress"
        private const val TABLE_QUIZ = "cau_hoi_quiz"
        private const val TABLE_ON_TAP = "cau_hoi_on_tap"
    }

    override fun onConfigure(db: SQLiteDatabase) {
        super.onConfigure(db)
        db.enableWriteAheadLogging()
    }

    fun hasOfflineEvents(): Boolean {
        return try {
            val db = readableDatabase
            db.rawQuery("SELECT 1 FROM $TABLE_EVENTS LIMIT 1", null).use { cursor ->
                cursor.moveToFirst()
            }
        } catch (e: Exception) {
            false
        }
    }

    override fun onCreate(db: SQLiteDatabase) {
        val createErasTable = """
            CREATE TABLE $TABLE_ERAS (
                id INTEGER PRIMARY KEY,
                ten_giai_doan TEXT,
                nam_bat_dau INTEGER,
                nam_ket_thuc INTEGER,
                mo_ta TEXT
            )
        """.trimIndent()

        val createEventsTable = """
            CREATE TABLE $TABLE_EVENTS (
                id INTEGER PRIMARY KEY,
                id_giai_doan INTEGER,
                ten_sukien TEXT,
                nam_dien_ra INTEGER,
                thang_dien_ra INTEGER,
                ngay_dien_ra INTEGER,
                noi_dung_tom_tat TEXT,
                noi_dung_chi_tiet TEXT,
                thumbnail_url TEXT
            )
        """.trimIndent()

        val createLinksTable = """
            CREATE TABLE $TABLE_LINKS (
                id_sukien_goc INTEGER,
                id_sukien_lien_quan INTEGER,
                loai_lien_ket TEXT,
                PRIMARY KEY (id_sukien_goc, id_sukien_lien_quan, loai_lien_ket)
            )
        """.trimIndent()

        val createReadingProgressTable = """
            CREATE TABLE $TABLE_READING_PROGRESS (
                id_user TEXT,
                id_sukien INTEGER,
                toa_do_scroll INTEGER,
                phan_tram_hoan_thanh REAL,
                da_hoan_thanh INTEGER,
                is_synced INTEGER DEFAULT 0,
                updated_at INTEGER,
                PRIMARY KEY (id_user, id_sukien)
            )
        """.trimIndent()

        val createQuizTable = """
            CREATE TABLE $TABLE_QUIZ (
                id INTEGER PRIMARY KEY,
                id_sukien INTEGER,
                cau_hoi TEXT,
                dap_an_a TEXT,
                dap_an_b TEXT,
                dap_an_c TEXT,
                dap_an_d TEXT,
                dap_an_dung TEXT,
                giai_thich TEXT
            )
        """.trimIndent()

        val createOnTapTable = """
            CREATE TABLE $TABLE_ON_TAP (
                id INTEGER PRIMARY KEY,
                id_sukien INTEGER,
                cau_hoi TEXT,
                dap_an_a TEXT,
                dap_an_b TEXT,
                dap_an_c TEXT,
                dap_an_d TEXT,
                dap_an_dung TEXT,
                giai_thich TEXT
            )
        """.trimIndent()

        db.execSQL(createErasTable)
        db.execSQL(createEventsTable)
        db.execSQL(createLinksTable)
        db.execSQL(createReadingProgressTable)
        db.execSQL(createQuizTable)
        db.execSQL(createOnTapTable)
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        db.execSQL("DROP TABLE IF EXISTS $TABLE_ERAS")
        db.execSQL("DROP TABLE IF EXISTS $TABLE_EVENTS")
        db.execSQL("DROP TABLE IF EXISTS $TABLE_LINKS")
        db.execSQL("DROP TABLE IF EXISTS $TABLE_READING_PROGRESS")
        db.execSQL("DROP TABLE IF EXISTS $TABLE_QUIZ")
        db.execSQL("DROP TABLE IF EXISTS $TABLE_ON_TAP")
        onCreate(db)
    }

    // 1. Lưu toàn bộ gói OfflinePackResponse vào SQLite trong 1 transaction tốc độ cao
    fun saveOfflinePack(pack: OfflinePackResponse) {
        val db = writableDatabase
        db.beginTransaction()
        try {
            // Save Eras
            for (era in pack.eras) {
                val cv = ContentValues().apply {
                    put("id", era.id)
                    put("ten_giai_doan", era.tenGiaiDoan)
                    put("nam_bat_dau", era.namBatDau)
                    put("nam_ket_thuc", era.namKetThuc)
                    put("mo_ta", era.moTa)
                }
                db.insertWithOnConflict(TABLE_ERAS, null, cv, SQLiteDatabase.CONFLICT_REPLACE)
            }

            // Save Events (Chỉ update noi_dung_chi_tiet nếu không rỗng để không đè mất bài đọc đầy đủ)
            for (ev in pack.events) {
                val cv = ContentValues().apply {
                    put("id", ev.id)
                    put("id_giai_doan", ev.idGiaiDoan)
                    put("ten_sukien", ev.tenSukien)
                    put("nam_dien_ra", ev.namDienRa)
                    put("thang_dien_ra", ev.thangDienRa)
                    put("ngay_dien_ra", ev.ngayDienRa)
                    put("noi_dung_tom_tat", ev.noiDungTomTat)
                    if (!ev.noiDungChiTiet.isNullOrBlank()) {
                        put("noi_dung_chi_tiet", ev.noiDungChiTiet)
                    }
                    put("thumbnail_url", ev.thumbnailUrl)
                }
                val affected = db.update(TABLE_EVENTS, cv, "id = ?", arrayOf(ev.id.toString()))
                if (affected == 0) {
                    db.insert(TABLE_EVENTS, null, cv)
                }
            }

            // Save Links (Không cài FK cứng để tránh lỗi Partial Sync)
            for (link in pack.links) {
                val cv = ContentValues().apply {
                    put("id_sukien_goc", link.idSukienGoc)
                    put("id_sukien_lien_quan", link.idSukienLienQuan)
                    put("loai_lien_ket", link.loaiLienKet)
                }
                db.insertWithOnConflict(TABLE_LINKS, null, cv, SQLiteDatabase.CONFLICT_REPLACE)
            }

            // Save Quiz
            for (q in pack.cauHoiQuiz) {
                val cv = ContentValues().apply {
                    put("id", q.id)
                    put("id_sukien", q.idSukien)
                    put("cau_hoi", q.cauHoi)
                    put("dap_an_a", q.dapAnA)
                    put("dap_an_b", q.dapAnB)
                    put("dap_an_c", q.dapAnC)
                    put("dap_an_d", q.dapAnD)
                    put("dap_an_dung", q.dapAnDung)
                    put("giai_thich", q.giaiThich)
                }
                db.insertWithOnConflict(TABLE_QUIZ, null, cv, SQLiteDatabase.CONFLICT_REPLACE)
            }

            // Save On Tap
            for (q in pack.cauHoiOnTap) {
                val cv = ContentValues().apply {
                    put("id", q.id)
                    put("id_sukien", q.idSukien)
                    put("cau_hoi", q.cauHoi)
                    put("dap_an_a", q.dapAnA)
                    put("dap_an_b", q.dapAnB)
                    put("dap_an_c", q.dapAnC)
                    put("dap_an_d", q.dapAnD)
                    put("dap_an_dung", q.dapAnDung)
                    put("giai_thich", q.giaiThich)
                }
                db.insertWithOnConflict(TABLE_ON_TAP, null, cv, SQLiteDatabase.CONFLICT_REPLACE)
            }

            db.setTransactionSuccessful()
            Log.d("OfflineDatabaseHelper", "Successfully saved offline pack with ${pack.events.size} events & ${pack.links.size} links")
        } catch (e: Exception) {
            Log.e("OfflineDatabaseHelper", "Error saving offline pack", e)
        } finally {
            db.endTransaction()
        }
    }

    // 2. Lấy danh sách sự kiện vẽ cây Timeline 3 cấp khi Offline
    fun getAllOfflineStreamItems(eraId: Int? = null): List<StreamEventItem> {
        val list = mutableListOf<StreamEventItem>()
        val db = readableDatabase

        var query = """
            SELECT e.id, e.id_giai_doan, r.ten_giai_doan, e.nam_dien_ra, e.thang_dien_ra, e.ngay_dien_ra, e.ten_sukien, e.noi_dung_tom_tat, e.thumbnail_url
            FROM $TABLE_EVENTS e
            LEFT JOIN $TABLE_ERAS r ON e.id_giai_doan = r.id
        """.trimIndent()

        val args = mutableListOf<String>()
        if (eraId != null) {
            query += " WHERE e.id_giai_doan = ?"
            args.add(eraId.toString())
        }
        query += " ORDER BY e.nam_dien_ra ASC, e.thang_dien_ra ASC, e.ngay_dien_ra ASC"

        val cursor = db.rawQuery(query, args.toTypedArray())
        cursor.use { c ->
            while (c.moveToNext()) {
                val item = StreamEventItem(
                    id = c.getInt(0),
                    id_giai_doan = if (c.isNull(1)) null else c.getInt(1),
                    ten_giai_doan = if (c.isNull(2)) null else c.getString(2),
                    nam_dien_ra = if (c.isNull(3)) null else c.getInt(3),
                    thang_dien_ra = if (c.isNull(4)) null else c.getInt(4),
                    ngay_dien_ra = if (c.isNull(5)) null else c.getInt(5),
                    ten_sukien = if (c.isNull(6)) null else c.getString(6),
                    noi_dung_tom_tat = if (c.isNull(7)) null else c.getString(7),
                    thumbnail_url = if (c.isNull(8)) null else c.getString(8)
                )
                list.add(item)
            }
        }
        return list
    }

    // 3. Lấy chi tiết sự kiện theo Năm
    fun getOfflineYearDetail(year: Int): YearDetailResponse {
        val db = readableDatabase
        val eventList = mutableListOf<EventItem>()
        var eraId: Int? = null
        var eraName: String? = null

        val query = """
            SELECT e.id, e.id_giai_doan, r.ten_giai_doan, e.ten_sukien, e.nam_dien_ra, e.thang_dien_ra, e.ngay_dien_ra, e.noi_dung_tom_tat, e.thumbnail_url
            FROM $TABLE_EVENTS e
            LEFT JOIN $TABLE_ERAS r ON e.id_giai_doan = r.id
            WHERE e.nam_dien_ra = ?
            ORDER BY e.thang_dien_ra ASC, e.ngay_dien_ra ASC
        """.trimIndent()

        val cursor = db.rawQuery(query, arrayOf(year.toString()))
        cursor.use { c ->
            while (c.moveToNext()) {
                if (eraId == null && !c.isNull(1)) eraId = c.getInt(1)
                if (eraName == null && !c.isNull(2)) eraName = c.getString(2)

                eventList.add(
                    EventItem(
                        id = c.getInt(0),
                        ten_sukien = c.getString(3) ?: "",
                        nam_dien_ra = if (c.isNull(4)) null else c.getInt(4),
                        thang_dien_ra = if (c.isNull(5)) null else c.getInt(5),
                        ngay_dien_ra = if (c.isNull(6)) null else c.getInt(6),
                        noi_dung_tom_tat = if (c.isNull(7)) null else c.getString(7),
                        thumbnail_url = if (c.isNull(8)) null else c.getString(8)
                    )
                )
            }
        }

        val monthsMap = eventList.groupBy { it.thang_dien_ra ?: 0 }
        val monthDataList = monthsMap.map { (monthNum, events) ->
            MonthData(
                thang = if (monthNum == 0) null else monthNum,
                label = if (monthNum == 0) "Chưa rõ tháng" else "Tháng $monthNum",
                events = events
            )
        }.sortedBy { it.thang ?: 0 }

        return YearDetailResponse(
            year = year,
            id_giai_doan = eraId,
            ten_giai_doan = eraName,
            can_zoom_to_months = monthDataList.isNotEmpty(),
            zoom_state = "MONTH",
            total_events = eventList.size,
            months = monthDataList
        )
    }

    // 4. Lấy chi tiết bài viết sự kiện khi Offline (kèm CausalLinksDto & Ưu tiên noi_dung_chi_tiet)
    fun getOfflineEventDetail(eventId: Int): EventDetailResponse? {
        val db = readableDatabase
        val query = """
            SELECT e.id, e.id_giai_doan, r.ten_giai_doan, e.ten_sukien, e.nam_dien_ra, e.thang_dien_ra, e.ngay_dien_ra, e.noi_dung_tom_tat, e.noi_dung_chi_tiet, e.thumbnail_url
            FROM $TABLE_EVENTS e
            LEFT JOIN $TABLE_ERAS r ON e.id_giai_doan = r.id
            WHERE e.id = ?
        """.trimIndent()

        val cursor = db.rawQuery(query, arrayOf(eventId.toString()))
        cursor.use { c ->
            if (c.moveToFirst()) {
                val id = c.getInt(0)
                val eraId = if (c.isNull(1)) null else c.getInt(1)
                val eraName = if (c.isNull(2)) null else c.getString(2)
                val title = c.getString(3)
                val year = if (c.isNull(4)) null else c.getInt(4)
                val month = if (c.isNull(5)) null else c.getInt(5)
                val day = if (c.isNull(6)) null else c.getInt(6)
                val summary = if (c.isNull(7)) null else c.getString(7)
                val detailRaw = if (!c.isNull(8) && !c.getString(8).isNullOrBlank()) c.getString(8) else summary
                val thumb = if (c.isNull(9)) null else c.getString(9)

                val mediaList = mutableListOf<EventMediaDto>()
                if (!thumb.isNullOrBlank()) {
                    mediaList.add(
                        EventMediaDto(
                            id = id,
                            loai_media = "IMAGE",
                            url_link = thumb,
                            tieu_de = title,
                            is_thumbnail = true
                        )
                    )
                }

                // Query Causal Links từ bảng links
                val tienDeList = mutableListOf<RelatedEventNodeDto>()
                val ketQuaList = mutableListOf<RelatedEventNodeDto>()

                val linkQuery = """
                    SELECT l.loai_lien_ket, e2.id, e2.ten_sukien, e2.nam_dien_ra
                    FROM $TABLE_LINKS l
                    JOIN $TABLE_EVENTS e2 ON l.id_sukien_lien_quan = e2.id
                    WHERE l.id_sukien_goc = ?
                """.trimIndent()

                val linkCursor = db.rawQuery(linkQuery, arrayOf(eventId.toString()))
                linkCursor.use { lc ->
                    while (lc.moveToNext()) {
                        val type = lc.getString(0)
                        val rNode = RelatedEventNodeDto(
                            id = lc.getInt(1),
                            ten_sukien = if (lc.isNull(2)) null else lc.getString(2),
                            nam_dien_ra = if (lc.isNull(3)) null else lc.getInt(3)
                        )
                        if (type == "TIEN_DE") {
                            tienDeList.add(rNode)
                        } else if (type == "KET_QUA") {
                            ketQuaList.add(rNode)
                        }
                    }
                }

                return EventDetailResponse(
                    id = id,
                    ten_sukien = title,
                    giai_doan = EraSimpleInfoDto(id = eraId, ten_giai_doan = eraName),
                    nam_dien_ra = year,
                    thang_dien_ra = month,
                    ngay_dien_ra = day,
                    noi_dung_tom_tat = summary,
                    noi_dung_chi_tiet = detailRaw,
                    noi_dung_chi_tiet_linked = detailRaw,
                    media = mediaList,
                    lien_ket_su_kien = CausalLinksDto(tienDe = tienDeList, ketQua = ketQuaList)
                )
            }
        }
        return null
    }

    // 5. Tìm kiếm sự kiện khi Offline
    fun searchOfflineEvents(query: String, limit: Int = 30): List<SearchEventItemDto> {
        val list = mutableListOf<SearchEventItemDto>()
        val db = readableDatabase
        val sql = """
            SELECT e.id, e.id_giai_doan, r.ten_giai_doan, e.ten_sukien, e.nam_dien_ra, e.thang_dien_ra, e.ngay_dien_ra, e.noi_dung_tom_tat, e.thumbnail_url
            FROM $TABLE_EVENTS e
            LEFT JOIN $TABLE_ERAS r ON e.id_giai_doan = r.id
            WHERE e.ten_sukien LIKE ? OR e.noi_dung_tom_tat LIKE ? OR CAST(e.nam_dien_ra AS TEXT) LIKE ?
            LIMIT ?
        """.trimIndent()

        val searchPattern = "%$query%"
        val cursor = db.rawQuery(sql, arrayOf(searchPattern, searchPattern, searchPattern, limit.toString()))
        cursor.use { c ->
            while (c.moveToNext()) {
                list.add(
                    SearchEventItemDto(
                        id = c.getInt(0),
                        id_giai_doan = if (c.isNull(1)) null else c.getInt(1),
                        ten_giai_doan = if (c.isNull(2)) null else c.getString(2),
                        ten_sukien = if (c.isNull(3)) null else c.getString(3),
                        nam_dien_ra = if (c.isNull(4)) null else c.getInt(4),
                        thang_dien_ra = if (c.isNull(5)) null else c.getInt(5),
                        ngay_dien_ra = if (c.isNull(6)) null else c.getInt(6),
                        noi_dung_tom_tat = if (c.isNull(7)) null else c.getString(7),
                        thumbnail_url = if (c.isNull(8)) null else c.getString(8)
                    )
                )
            }
        }
        return list
    }

    // 6. Quản lý Tiến trình đọc trong SQLite
    fun saveLocalReadingProgress(userId: String, eventId: Int, scrollY: Int, percent: Double, completed: Boolean, isSynced: Boolean) {
        val db = writableDatabase
        val finalPercent = if (completed || percent >= 85.0) 100.0 else percent
        val isCompleted = completed || percent >= 85.0
        val cv = ContentValues().apply {
            put("id_user", userId)
            put("id_sukien", eventId)
            put("toa_do_scroll", scrollY)
            put("phan_tram_hoan_thanh", finalPercent)
            put("da_hoan_thanh", if (isCompleted) 1 else 0)
            put("is_synced", if (isSynced) 1 else 0)
            put("updated_at", System.currentTimeMillis())
        }
        db.insertWithOnConflict(TABLE_READING_PROGRESS, null, cv, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun getCompletedEventIds(): Set<Int> {
        val userId = com.example.vietnamhistoryapp.data.pref.SessionManager(appContext).getUserId()
        if (userId.isNullOrBlank() || userId == "GUEST") return emptySet()

        val set = mutableSetOf<Int>()
        val db = readableDatabase
        val cursor = db.rawQuery(
            "SELECT DISTINCT id_sukien FROM $TABLE_READING_PROGRESS WHERE id_user = ? AND da_hoan_thanh = 1",
            arrayOf(userId)
        )
        cursor.use { c ->
            while (c.moveToNext()) {
                set.add(c.getInt(0))
            }
        }
        return set
    }

    fun clearGuestReadingProgress() {
        try {
            writableDatabase.delete(TABLE_READING_PROGRESS, "id_user = ?", arrayOf("GUEST"))
        } catch (e: Exception) {
            Log.w("OfflineDatabaseHelper", "Error clearing guest reading progress", e)
        }
    }

    fun getLocalReadingProgress(userId: String, eventId: Int): EventReadingProgressResponse? {
        val db = readableDatabase
        val cursor = db.rawQuery(
            "SELECT toa_do_scroll, phan_tram_hoan_thanh, da_hoan_thanh FROM $TABLE_READING_PROGRESS WHERE id_user = ? AND id_sukien = ?",
            arrayOf(userId, eventId.toString())
        )
        cursor.use { c ->
            if (c.moveToFirst()) {
                val scrollY = c.getInt(0)
                val rawPercent = c.getDouble(1)
                val completed = c.getInt(2) == 1
                val finalPercent = if (completed || rawPercent >= 85.0) 100.0 else rawPercent
                val isCompleted = completed || rawPercent >= 85.0

                return EventReadingProgressResponse(
                    idSukien = eventId,
                    toaDoScroll = scrollY,
                    phanTramHoanThanh = finalPercent,
                    daHoanThanh = isCompleted,
                    quizUnlocked = isCompleted || finalPercent >= 85.0
                )
            }
        }
        return null
    }

    fun getUnsyncedReadingProgress(): List<ReadingProgressRequest> {
        val list = mutableListOf<ReadingProgressRequest>()
        val db = readableDatabase
        val cursor = db.rawQuery(
            "SELECT id_user, id_sukien, toa_do_scroll, phan_tram_hoan_thanh, da_hoan_thanh FROM $TABLE_READING_PROGRESS WHERE is_synced = 0",
            null
        )
        cursor.use { c ->
            while (c.moveToNext()) {
                list.add(
                    ReadingProgressRequest(
                        idUser = c.getString(0),
                        idSukien = c.getInt(1),
                        toaDoScroll = c.getInt(2),
                        phanTramHoanThanh = c.getDouble(3),
                        daHoanThanh = c.getInt(4) == 1
                    )
                )
            }
        }
        return list
    }

    fun markReadingProgressSynced(userId: String, eventId: Int) {
        val db = writableDatabase
        val cv = ContentValues().apply {
            put("is_synced", 1)
        }
        db.update(
            TABLE_READING_PROGRESS,
            cv,
            "id_user = ? AND id_sukien = ?",
            arrayOf(userId, eventId.toString())
        )
    }

    // 7. Lấy Quiz sự kiện khi Offline
    fun getOfflineEventQuiz(eventId: Int): List<QuestionDto> {
        val list = mutableListOf<QuestionDto>()
        val db = readableDatabase
        var cursor = db.rawQuery("SELECT * FROM $TABLE_QUIZ WHERE id_sukien = ?", arrayOf(eventId.toString()))

        if (!cursor.moveToFirst()) {
            cursor.close()
            cursor = db.rawQuery("SELECT * FROM $TABLE_QUIZ LIMIT 5", null)
        }

        cursor.use { c ->
            while (c.moveToNext()) {
                list.add(
                    QuestionDto(
                        id = c.getInt(0),
                        idSukien = if (c.isNull(1)) null else c.getInt(1),
                        cauHoi = c.getString(2) ?: "",
                        dapAnA = c.getString(3) ?: "",
                        dapAnB = c.getString(4) ?: "",
                        dapAnC = c.getString(5) ?: "",
                        dapAnD = c.getString(6) ?: "",
                        dapAnDung = c.getString(7) ?: "A",
                        giaiThich = if (c.isNull(8)) null else c.getString(8)
                    )
                )
            }
        }
        return list
    }

    // 8. Lấy câu hỏi Ôn tập khi Offline
    fun getOfflineReviewQuestions(randomLimit: Int?): List<QuestionDto> {
        val list = mutableListOf<QuestionDto>()
        val db = readableDatabase
        val sql = if (randomLimit != null) {
            "SELECT * FROM $TABLE_ON_TAP ORDER BY RANDOM() LIMIT $randomLimit"
        } else {
            "SELECT * FROM $TABLE_ON_TAP"
        }

        val cursor = db.rawQuery(sql, null)
        cursor.use { c ->
            while (c.moveToNext()) {
                list.add(
                    QuestionDto(
                        id = c.getInt(0),
                        idSukien = if (c.isNull(1)) null else c.getInt(1),
                        cauHoi = c.getString(2) ?: "",
                        dapAnA = c.getString(3) ?: "",
                        dapAnB = c.getString(4) ?: "",
                        dapAnC = c.getString(5) ?: "",
                        dapAnD = c.getString(6) ?: "",
                        dapAnDung = c.getString(7) ?: "A",
                        giaiThich = if (c.isNull(8)) null else c.getString(8)
                    )
                )
            }
        }
        return list
    }
}
