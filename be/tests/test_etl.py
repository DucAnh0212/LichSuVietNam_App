import os
import sys
import types
import unittest
from unittest.mock import patch

BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BE_DIR not in sys.path:
    sys.path.insert(0, BE_DIR)

from etl.audit_clean_events import audit_and_clean_db, detect_event_date_fix, normalize_link_direction
from etl.cloud_helper import build_event_image_id, slugify_vietnamese
from etl.crawl_wiki import (
    auto_detect_date,
    extract_title_year_constraint,
    find_era_id,
    is_offtopic_contemporary_title,
)
from etl.crawl_youtube import evaluate_video_relevance
from etl.data_cleaner import clean_wiki_text, parse_century_year, parse_historical_date
from etl.seed_eras import DANH_SACH_GIAI_DOAN


def _build_era_objs():
    return [
        types.SimpleNamespace(
            id=idx,
            ten_giai_doan=item["ten"],
            nam_bat_dau=item["bat_dau"],
            nam_ket_thuc=item["ket_thuc"],
            loai_hinh=item["loai"],
        )
        for idx, item in enumerate(DANH_SACH_GIAI_DOAN, 1)
    ]


class ETLPipelineTests(unittest.TestCase):
    def setUp(self):
        self.eras = _build_era_objs()
        self.era_by_id = {e.id: e.ten_giai_doan for e in self.eras}

    # 1. PARSER NGÀY THÁNG KHÔNG LẤY NHẦM SỐ QUÂN / TCN LẠC NGỮ CẢNH
    def test_parse_historical_date_accuracy(self):
        self.assertEqual(parse_historical_date("ngày 7 tháng 5 năm 1954"), (1954, 5, 7))
        self.assertEqual(parse_historical_date("30/4/1975"), (1975, 4, 30))
        self.assertEqual(parse_historical_date("tháng 11 năm 938"), (938, 11, None))
        self.assertEqual(parse_historical_date("năm 2879 TCN"), (-2879, None, None))
        self.assertEqual(parse_historical_date("ngày 2 tháng 9", default_year=1945), (1945, 9, 2))
        # Ngày 31/2 không hợp lệ -> chỉ giữ tháng/năm, bỏ ngày
        self.assertEqual(parse_historical_date("ngày 31 tháng 2 năm 1954"), (1954, 2, None))
        # Dạng tháng gạch ngang (VD: đầu tháng 3-1968) và parse thế kỷ
        self.assertEqual(parse_historical_date("đầu tháng 3-1968"), (1968, 3, None))
        self.assertEqual(parse_century_year("diễn ra vào đầu thế kỷ VII"), 615)
        self.assertEqual(parse_century_year("cuối thế kỷ 2 TCN"), -115)

    def test_auto_detect_date_ignores_troop_counts_and_stray_bce(self):
        long_text = (
            "Trận Bạch Đằng diễn ra vào tháng 4 năm 1288 trên sông Bạch Đằng, kế thừa truyền thống "
            "giữ nước từ thời Hùng Vương (2879 TCN). "
            + ("Chi tiết chiến thuật và diễn biến lịch sử. " * 25)
            + "Quân địch thiệt hại khoảng 450 chiến thuyền và 600 binh sĩ."
        )
        y, m, d = auto_detect_date("Trận Bạch Đằng (1288)", long_text, infobox_date_text="Thời gian 9 tháng 4 năm 1288")
        self.assertEqual((y, m, d), (1288, 4, 9))

        # Không có Infobox: vẫn lấy 1288, không bị số 600 cuối đoạn hay chữ TCN ở xa làm sai dấu
        y2, m2, _ = auto_detect_date("Trận Bạch Đằng (1288)", long_text, infobox_date_text="")
        self.assertEqual(y2, 1288)
        self.assertEqual(m2, 4)

    # 2. GÁN ĐÚNG THỜI KỲ TẠI CÁC MỐC GIAO THỜI (1945, 1954, 1975, 1986)
    def test_find_era_id_transition_years(self):
        # 1954: Điện Biên Phủ (7/5) và Genève (21/7) phải thuộc Kháng chiến chống Pháp
        self.assertEqual(self.era_by_id[find_era_id(1954, self.eras, 5, 7)], "Kháng chiến chống Pháp (VNDCCH)")
        self.assertEqual(self.era_by_id[find_era_id(1954, self.eras, 7, 21)], "Kháng chiến chống Pháp (VNDCCH)")
        self.assertEqual(self.era_by_id[find_era_id(1954, self.eras, 9, 1)], "Kháng chiến chống Mỹ cứu nước")

        # 1975: Chiến dịch Tây Nguyên (4/3) & Hồ Chí Minh (30/4) phải thuộc Kháng chiến chống Mỹ
        self.assertEqual(self.era_by_id[find_era_id(1975, self.eras, 3, 4)], "Kháng chiến chống Mỹ cứu nước")
        self.assertEqual(self.era_by_id[find_era_id(1975, self.eras, 4, 30)], "Kháng chiến chống Mỹ cứu nước")
        self.assertEqual(self.era_by_id[find_era_id(1975, self.eras, 7, 1)], "Thời kỳ Thống nhất & Bao cấp")

        # 1945: Cách mạng Tháng Tám (19/8) -> Kháng chiến chống Pháp; trước đó -> Pháp thuộc
        self.assertEqual(self.era_by_id[find_era_id(1945, self.eras, 3, 9)], "Thời kỳ Pháp thuộc")
        self.assertEqual(self.era_by_id[find_era_id(1945, self.eras, 8, 19)], "Kháng chiến chống Pháp (VNDCCH)")

        # 1986: Đại hội VI (15/12) -> Đổi Mới & Hội nhập
        self.assertEqual(self.era_by_id[find_era_id(1986, self.eras, 12, 15)], "Thời kỳ Đổi Mới & Hội nhập")

        # Năm ngoài biên -> None (không gán bừa phần tử 0)
        self.assertIsNone(find_era_id(3000, self.eras))

    # 3. BỘ LỌC YOUTUBE GIỮ PHIM TÀI LIỆU VTV NHIỀU TẬP & CHẶN GIẢ MẠO TÊN KÊNH
    def test_youtube_relevance_filter(self):
        ok_doc, trusted_doc, reason = evaluate_video_relevance(
            raw_title="Phim tài liệu Chiến dịch Điện Biên Phủ 1954 - Tập 1",
            channel_name="VTV1",
            raw_event_title="Chiến dịch Điện Biên Phủ",
            event_year=1954,
        )
        self.assertTrue(ok_doc, reason)
        self.assertTrue(trusted_doc)

        ok_spam, _, _ = evaluate_video_relevance(
            raw_title="Review phim Điện Biên Phủ tập 1 cực cuốn",
            channel_name="Kênh Giải Trí",
            raw_event_title="Chiến dịch Điện Biên Phủ",
            event_year=1954,
        )
        self.assertFalse(ok_spam)

        # Kênh chứa chuỗi con "vtv" nhưng không đúng biên từ -> KHÔNG được tin cậy
        ok_fake, trusted_fake, _ = evaluate_video_relevance(
            raw_title="Điện Biên Phủ đẹp quá đi chơi thôi",
            channel_name="lovevtv vlog",
            raw_event_title="Chiến dịch Điện Biên Phủ",
            event_year=1954,
        )
        self.assertFalse(trusted_fake)
        self.assertFalse(ok_fake)

        # Rác đường phố trùng tên danh nhân
        ok_street, _, _ = evaluate_video_relevance(
            raw_title="Mở rộng đường Hai Bà Trưng năm 2024",
            channel_name="Tin Tức Giao Thông",
            raw_event_title="Khởi nghĩa Hai Bà Trưng",
            event_year=40,
        )
        self.assertFalse(ok_street)

    # 4. CLEAN TEXT & CLOUD HELPER
    def test_clean_wiki_and_slug_helper(self):
        cleaned = clean_wiki_text("<p>Chiến thắng Bạch Đằng<sup class='reference'>[1]</sup> năm 938 [cần dẫn nguồn].</p>")
        self.assertEqual(cleaned, "Chiến thắng Bạch Đằng năm 938.")
        self.assertEqual(slugify_vietnamese("Khởi nghĩa Đinh Bộ Lĩnh"), "khoi_nghia_dinh_bo_linh")
        self.assertEqual(build_event_image_id(7, "Trận Bạch Đằng (938)", 938), "sk_0007_tran_bach_dang_938")
        self.assertEqual(build_event_image_id(1, "Văn Lang", -2879), "sk_0001_van_lang_2879tcn")

    # 5. SEED USERS: THANG ĐO 10..100% VÀ CHẠY LẠI KHÔNG CRASH UNIQUE CONSTRAINT
    def test_seed_users_scale_and_idempotency(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import StaticPool

        from database_config import Base, CORE_TABLES, GiaiDoanLichSu, SuKien, TienTrinhDoc
        from etl import seed_users

        eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=eng, tables=CORE_TABLES)
        test_session = sessionmaker(autocommit=False, autoflush=False, bind=eng, expire_on_commit=False)

        db = test_session()
        try:
            db.add(GiaiDoanLichSu(id=1, ten_giai_doan="Test Era", nam_bat_dau=900, nam_ket_thuc=1000, loai_hinh="PHONG_KIEN"))
            db.flush()
            db.add_all([
                SuKien(id=2, id_giai_doan=1, ten_sukien="Event A", nam_dien_ra=938),
                SuKien(id=3, id_giai_doan=1, ten_sukien="Event B", nam_dien_ra=939),
            ])
            db.commit()
        finally:
            db.close()

        orig = seed_users.SessionLocal
        seed_users.SessionLocal = test_session
        try:
            seed_users.seed_users_and_progress(num_random_users=2)
            # Chạy lần 2 không được lỗi uq_user_sukien trên admin_test
            seed_users.seed_users_and_progress(num_random_users=1)
        finally:
            seed_users.SessionLocal = orig

        db = test_session()
        try:
            rows = db.query(TienTrinhDoc).all()
            self.assertGreater(len(rows), 0)
            for row in rows:
                if row.da_hoan_thanh:
                    self.assertEqual(row.phan_tram_hoan_thanh, 100.0)
                else:
                    self.assertGreaterEqual(row.phan_tram_hoan_thanh, 10.0)
                    self.assertLessEqual(row.phan_tram_hoan_thanh, 85.0)
        finally:
            db.close()
            eng.dispose()

    # 6. PHÂN TRANG MEDIAWIKI CATEGORY (CMCONTINUE)
    def test_crawl_category_recursive_follows_cmcontinue(self):
        from unittest.mock import patch
        from etl import crawl_wiki

        pages = [
            {
                "query": {"categorymembers": [{"ns": 0, "title": "Sự kiện trang 1"}]},
                "continue": {"cmcontinue": "page2_token"},
            },
            {
                "query": {"categorymembers": [{"ns": 0, "title": "Sự kiện trang 2"}]},
            },
        ]
        call_idx = {"i": 0}

        class FakeResp:
            status_code = 200

            def __init__(self, payload):
                self._payload = payload

            def json(self):
                return self._payload

        def fake_get(_url, params=None, **_kwargs):
            idx = call_idx["i"]
            call_idx["i"] += 1
            return FakeResp(pages[idx])

        with patch.object(crawl_wiki.requests, "get", side_effect=fake_get), patch.object(crawl_wiki.time, "sleep"):
            titles = crawl_wiki.crawl_category_recursive("Thể loại:Test", depth=0)

        self.assertEqual(titles, {"Sự kiện trang 1", "Sự kiện trang 2"})
        self.assertEqual(call_idx["i"], 2)

    # 7. CHỐNG LỆCH NĂM TIÊU ĐỀ (TRẬN ĐỒ BÀN 1377) & LỌC BÀI THỜI SỰ ĐƯƠNG ĐẠI
    def test_title_year_lock_and_contemporary_offtopic_filter(self):
        self.assertEqual(extract_title_year_constraint("Trận Đồ Bàn (1377)"), (1377, 1377))
        self.assertEqual(extract_title_year_constraint("Chiến tranh Việt–Chiêm (1367–1396)"), (1367, 1396))
        self.assertEqual(extract_title_year_constraint("Chiến tranh Việt Nam (miền Nam, 1960–1965)"), (1960, 1965))
        self.assertEqual(extract_title_year_constraint("Chiến cục Đông Xuân 1953–1954"), (1953, 1954))
        self.assertEqual(extract_title_year_constraint("Trận Cổ Loa (207 TCN)"), (-207, -207))
        self.assertEqual(extract_title_year_constraint("Hiệp định Paris 1973"), (1973, 1973))
        self.assertEqual(extract_title_year_constraint("Loạn 12 sứ quân"), (None, None))

        # Infobox ghi năm xuất quân 24/01/1376 nhưng tiêu đề là (1377) -> khóa năm 1377 và không lấy ngày tháng năm 1376
        y, m, d = auto_detect_date(
            "Trận Đồ Bàn (1377)",
            "Trận Đồ Bàn diễn ra vào năm 1377 giữa Đại Việt và Chiêm Thành.",
            infobox_date_text="Thời gian: 24/01/1376 – 24/01/1377",
        )
        self.assertEqual((y, m, d), (1377, None, None))

        # Bài thời sự lạc tông bị gắn cờ, trong khi sự kiện lịch sử cổ/cận đại được giữ nguyên
        self.assertIsNotNone(is_offtopic_contemporary_title("Vương Đình Huệ từ chức Chủ tịch Quốc hội", 2024))
        self.assertIsNotNone(is_offtopic_contemporary_title("Sự kiện nổi bật năm 2025", 2025))
        self.assertIsNone(is_offtopic_contemporary_title("Vụ án Lệ Chi Viên", 1442))
        self.assertIsNone(is_offtopic_contemporary_title("Đổi Mới", 1986))

    # 8. SCRIPT AUDIT & DỌN DỮ LIỆU DB 1 (DRY-RUN & APPLY + BACKUP JSON)
    def test_audit_and_clean_db_dry_run_and_apply(self):
        import json
        import tempfile
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import StaticPool

        from database_config import Base, CORE_TABLES, GiaiDoanLichSu, LienKetSuKien, SuKien

        eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=eng, tables=CORE_TABLES)
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=eng)

        db = SessionLocal()
        try:
            for idx, item in enumerate(DANH_SACH_GIAI_DOAN, 1):
                db.add(
                    GiaiDoanLichSu(
                        id=idx,
                        ten_giai_doan=item["ten"],
                        nam_bat_dau=item["bat_dau"],
                        nam_ket_thuc=item["ket_thuc"],
                        loai_hinh=item["loai"],
                    )
                )
            db.flush()

            # 1: Trận Đồ Bàn (1377) bị lưu sai 24/01/1376
            # 2: Thảm sát Đắk Sơn bị lưu sai năm 200 (gán sai giai đoạn Bắc thuộc)
            # 3: Bài thời sự đương đại 2025 lạc tông
            # 4: Chiến tranh Việt–Chiêm (1367–1396) lưu 1367 hợp lệ
            # 5 & 6: 2 bài lịch sử bị lưu sai năm 2021/2025 -> phải sửa về năm gốc chứ KHÔNG xóa
            # 7 & 8: bài năm 0 (Fracture Jaw) & năm 3 (Khởi nghĩa Lê Ngọc) + bài ngoại lai Canada (#9)
            db.add_all([
                SuKien(id=1, id_giai_doan=12, ten_sukien="Trận Đồ Bàn (1377)", nam_dien_ra=1376, thang_dien_ra=1, ngay_dien_ra=24),
                SuKien(id=2, id_giai_doan=5, ten_sukien="Thảm sát Đắk Sơn", nam_dien_ra=200, noi_dung_tom_tat="Xảy ra ngày 5 tháng 12 năm 1967."),
                SuKien(id=3, id_giai_doan=24, ten_sukien="Vương Đình Huệ từ chức", nam_dien_ra=2025),
                SuKien(id=4, id_giai_doan=12, ten_sukien="Chiến tranh Việt–Chiêm (1367–1396)", nam_dien_ra=1367),
                SuKien(id=5, id_giai_doan=24, ten_sukien="Bộ chỉ huy Quân sự Hàn Quốc tại Việt Nam", nam_dien_ra=2021),
                SuKien(id=6, id_giai_doan=24, ten_sukien="Quần thể di tích Tây Sơn Thượng đạo", nam_dien_ra=2025),
                SuKien(id=7, id_giai_doan=3, ten_sukien="Fracture Jaw", nam_dien_ra=0, thang_dien_ra=2),
                SuKien(id=8, id_giai_doan=3, ten_sukien="Khởi nghĩa Lê Ngọc", nam_dien_ra=3, noi_dung_tom_tat="Kháng chiến chống nhà Đường đầu thế kỷ VII."),
                SuKien(id=9, id_giai_doan=3, ten_sukien="Đạo luật S-219 (Canada)", nam_dien_ra=0),
            ])
            db.flush()
            # Liên kết 1 (1377) -> 4 (1367) hợp lệ nhưng sai chiều; liên kết 8 (618) -> 7 (1968) là nhiễu Navbox phải bị cắt
            db.add_all([
                LienKetSuKien(id_sukien_goc=1, id_sukien_lien_quan=4, loai_lien_ket="KET_QUA"),
                LienKetSuKien(id_sukien_goc=8, id_sukien_lien_quan=7, loai_lien_ket="KET_QUA"),
            ])
            db.commit()

            # Dry-run: báo cáo đầy đủ nhưng KHÔNG sửa DB
            dry_report = audit_and_clean_db(db, apply=False)
            self.assertEqual(dry_report["date_fixes_count"], 6)
            self.assertEqual(dry_report["offtopic_deletes_count"], 2)
            self.assertEqual(dry_report["link_prunes_count"], 1)
            self.assertEqual(dry_report["link_fixes_count"], 1)
            self.assertEqual(dry_report["remaining_year_0_39_count"], 0)
            self.assertEqual(db.query(SuKien).count(), 9)
            self.assertEqual(db.query(SuKien).filter_by(id=1).first().nam_dien_ra, 1376)

            # Apply + xuất backup JSON
            with tempfile.TemporaryDirectory() as tmpdir:
                backup_file = os.path.join(tmpdir, "backup.json")
                apply_report = audit_and_clean_db(db, apply=True, backup_path=backup_file)
                self.assertEqual(apply_report["mode"], "apply")
                self.assertTrue(os.path.exists(backup_file))
                with open(backup_file, "r", encoding="utf-8") as fh:
                    saved = json.load(fh)
                self.assertEqual(saved["offtopic_deletes_count"], 2)

            self.assertEqual(db.query(SuKien).count(), 7)
            self.assertIsNone(db.query(SuKien).filter_by(id=3).first())
            self.assertIsNone(db.query(SuKien).filter_by(id=9).first())

            ev1 = db.query(SuKien).filter_by(id=1).first()
            self.assertEqual((ev1.nam_dien_ra, ev1.thang_dien_ra, ev1.ngay_dien_ra), (1377, None, None))

            ev2 = db.query(SuKien).filter_by(id=2).first()
            self.assertEqual((ev2.nam_dien_ra, ev2.thang_dien_ra, ev2.ngay_dien_ra), (1967, 12, 5))
            era_my = db.query(GiaiDoanLichSu).filter_by(id=ev2.id_giai_doan).first()
            self.assertIn("chống Mỹ", era_my.ten_giai_doan)

            ev5 = db.query(SuKien).filter_by(id=5).first()
            self.assertEqual((ev5.nam_dien_ra, ev5.thang_dien_ra, ev5.ngay_dien_ra), (1965, 9, 25))
            ev6 = db.query(SuKien).filter_by(id=6).first()
            self.assertEqual(ev6.nam_dien_ra, 1771)
            ev7 = db.query(SuKien).filter_by(id=7).first()
            self.assertEqual(ev7.nam_dien_ra, 1968)
            ev8 = db.query(SuKien).filter_by(id=8).first()
            self.assertEqual(ev8.nam_dien_ra, 618)

            lk = db.query(LienKetSuKien).filter_by(id_sukien_goc=1, id_sukien_lien_quan=4).first()
            self.assertEqual(lk.loai_lien_ket, normalize_link_direction(1377, 1367))
            self.assertEqual(lk.loai_lien_ket, "TIEN_DE")
            self.assertIsNone(db.query(LienKetSuKien).filter_by(id_sukien_goc=8, id_sukien_lien_quan=7).first())
        finally:
            db.close()
            eng.dispose()

    def test_backfill_images_repair_pageimages_and_download_guard(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import StaticPool

        from database_config import Base, CORE_TABLES, GiaiDoanLichSu, Media, SuKien
        from etl import backfill_images, crawl_wiki

        # 1. Bộ lọc URL ảnh loại bỏ icon/tài liệu không hợp lệ
        self.assertTrue(crawl_wiki.is_valid_image_url("https://upload.wikimedia.org/wikipedia/commons/a/ab/BachDang.jpg"))
        self.assertFalse(crawl_wiki.is_valid_image_url("https://upload.wikimedia.org/wikipedia/commons/Flag_of_Vietnam.svg.png"))
        self.assertFalse(crawl_wiki.is_valid_image_url("https://upload.wikimedia.org/wikipedia/commons/Doc.pdf?utm_source=viwiki"))

        # 2. safe_download_image_bytes giữ nguyên URL chuẩn >= 400px đầu tiên (không ép 800px gây 404/429)
        called_urls = []

        class FakeImgResp:
            def __init__(self, status_code=200, content=b"x" * 2048, ctype="image/jpeg"):
                self.status_code = status_code
                self.content = content
                self.headers = {"Content-Type": ctype}

        def fake_get_img(url, **_kwargs):
            called_urls.append(url)
            return FakeImgResp()

        with patch("etl.crawl_wiki.requests.get", side_effect=fake_get_img):
            data = crawl_wiki.safe_download_image_bytes(
                "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Photo.jpg/960px-Photo.jpg"
            )
            self.assertEqual(len(data), 2048)
            self.assertEqual(called_urls[0], "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Photo.jpg/960px-Photo.jpg")

        # 3. fetch_pageimages_batch giải mã normalized + redirects và bỏ qua ảnh bị chặn
        class FakeWikiResp:
            status_code = 200

            def json(self):
                return {
                    "query": {
                        "normalized": [{"from": "cách mạng tháng tám", "to": "Cách mạng tháng Tám"}],
                        "redirects": [{"from": "Cách mạng tháng Tám", "to": "Cách mạng Tháng Tám"}],
                        "pages": {
                            "10": {
                                "title": "Cách mạng Tháng Tám",
                                "thumbnail": {"source": "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a1/Cmt8.jpg/960px-Cmt8.jpg"},
                            },
                            "11": {
                                "title": "Bài lỗi cờ",
                                "thumbnail": {"source": "https://upload.wikimedia.org/wikipedia/commons/Flag_of_X.svg.png"},
                            },
                        },
                    }
                }

        with patch("etl.backfill_images.requests.get", return_value=FakeWikiResp()):
            found = backfill_images.fetch_pageimages_batch(["cách mạng tháng tám", "Bài lỗi cờ"])
            self.assertEqual(
                found.get("cách mạng tháng tám"),
                "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a1/Cmt8.jpg/960px-Cmt8.jpg",
            )
            self.assertNotIn("Bài lỗi cờ", found)

        # 4. repair_existing_thumbnails xóa dòng 404 chết và bật is_thumbnail=True cho ảnh đầu tiên
        eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=eng, tables=CORE_TABLES)
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=eng)
        db = SessionLocal()
        try:
            db.add(GiaiDoanLichSu(id=1, ten_giai_doan="Test", nam_bat_dau=900, nam_ket_thuc=2000, loai_hinh="CHIEN_TRANH"))
            db.flush()
            db.add_all([
                SuKien(id=1, id_giai_doan=1, ten_sukien="Sự kiện A", nam_dien_ra=1945),
                SuKien(id=2, id_giai_doan=1, ten_sukien="Sự kiện B", nam_dien_ra=1954),
                SuKien(id=3, id_giai_doan=1, ten_sukien="Sự kiện C", nam_dien_ra=1975),
            ])
            db.flush()
            db.add_all([
                Media(id=10, id_sukien=1, loai_media="IMAGE", url_link="https://cdn.example.com/dead404.jpg", is_thumbnail=True),
                Media(id=11, id_sukien=1, loai_media="IMAGE", url_link="https://cdn.example.com/live1.jpg", is_thumbnail=False),
                Media(id=20, id_sukien=2, loai_media="YOUTUBE_VIDEO", url_link="https://youtube.com/watch?v=1", is_thumbnail=False),
                Media(id=21, id_sukien=2, loai_media="IMAGE", url_link="https://cdn.example.com/live2a.jpg", is_thumbnail=False),
                Media(id=22, id_sukien=2, loai_media="IMAGE", url_link="https://cdn.example.com/live2b.jpg", is_thumbnail=False),
                Media(id=30, id_sukien=3, loai_media="IMAGE", url_link="https://cdn.example.com/live3.jpg", is_thumbnail=True),
            ])
            db.commit()

            with patch("etl.backfill_images.check_url_is_404", side_effect=lambda u: "dead404" in u):
                stats = backfill_images.repair_existing_thumbnails(db, check_404=True, apply=True)

            self.assertEqual(stats["dead_404_deleted"], 1)
            self.assertEqual(stats["thumbnails_promoted"], 2)
            self.assertEqual(stats["already_has_thumbnail"], 1)
            self.assertIsNone(db.query(Media).filter_by(id=10).first())
            self.assertTrue(db.query(Media).filter_by(id=11).first().is_thumbnail)
            self.assertTrue(db.query(Media).filter_by(id=21).first().is_thumbnail)
            self.assertFalse(db.query(Media).filter_by(id=22).first().is_thumbnail)
            self.assertFalse(db.query(Media).filter_by(id=20).first().is_thumbnail)
            self.assertTrue(db.query(Media).filter_by(id=30).first().is_thumbnail)
        finally:
            db.close()
            eng.dispose()


if __name__ == "__main__":
    unittest.main()
