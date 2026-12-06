import os
import socket
import sys
import threading
import time
import unittest
import uuid

import requests
import uvicorn
from sqlalchemy import BigInteger, create_engine, event as sa_event
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BE_DIR not in sys.path:
    sys.path.insert(0, BE_DIR)

# Cho phép SQLite in-memory tạo DDL các bảng khai báo cho PostgreSQL
@compiles(PG_UUID, "sqlite")
def _compile_pg_uuid_sqlite(type_, compiler, **kw):
    return "CHAR(36)"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


def _patch_pg_uuid_sqlite_processors():
    orig_bind = PG_UUID.bind_processor
    orig_result = PG_UUID.result_processor

    def bind_processor(self, dialect):
        if dialect.name == "sqlite":
            def process(value):
                if value is None:
                    return None
                return str(value) if isinstance(value, uuid.UUID) else str(uuid.UUID(str(value)))
            return process
        return orig_bind(self, dialect)

    def result_processor(self, dialect, coltype):
        if dialect.name == "sqlite":
            def process(value):
                if value is None:
                    return None
                return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
            return process
        return orig_result(self, dialect, coltype)

    PG_UUID.bind_processor = bind_processor
    PG_UUID.result_processor = result_processor


_patch_pg_uuid_sqlite_processors()

import main as app_main
from database_config import (
    Base,
    CORE_TABLES,
    GiaiDoanLichSu,
    Media,
    SuKien,
    TUNG_TABLES,
    TienTrinhDoc,
    User,
)
from routers.quiz_comments import get_db as qc_get_db, get_quiz_db as qc_get_quiz_db


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class BookmarksAndHomeApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core_engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        cls.quiz_engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @sa_event.listens_for(cls.core_engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(bind=cls.core_engine, tables=CORE_TABLES)
        Base.metadata.create_all(bind=cls.quiz_engine, tables=TUNG_TABLES)

        cls.CoreSession = sessionmaker(autocommit=False, autoflush=False, bind=cls.core_engine)
        cls.QuizSession = sessionmaker(autocommit=False, autoflush=False, bind=cls.quiz_engine)

        def override_get_db():
            db = cls.CoreSession()
            try:
                yield db
            finally:
                db.close()

        def override_get_quiz_db():
            db = cls.QuizSession()
            try:
                yield db
            finally:
                db.close()

        app_main.app.dependency_overrides[app_main.get_db] = override_get_db
        app_main.app.dependency_overrides[qc_get_db] = override_get_db
        app_main.app.dependency_overrides[qc_get_quiz_db] = override_get_quiz_db

        # Seed dữ liệu mẫu ở DB chính
        cls.user_id = uuid.uuid4()
        with cls.CoreSession() as db:
            user = User(
                id=cls.user_id,
                username="tung_tester",
                email="tung@example.com",
                password_hash="hashed",
                ho_ten="Tùng Tester",
            )
            era1 = GiaiDoanLichSu(
                id=1,
                ten_giai_doan="Thời kỳ dựng nước",
                nam_bat_dau=-2879,
                nam_ket_thuc=-179,
                mo_ta_ngan="Văn Lang - Âu Lạc",
            )
            era2 = GiaiDoanLichSu(
                id=2,
                ten_giai_doan="Thời kỳ Ngô - Đinh - Tiền Lê",
                nam_bat_dau=938,
                nam_ket_thuc=1009,
                mo_ta_ngan="Mở đầu kỷ nguyên độc lập",
            )
            ev1 = SuKien(
                id=101,
                id_giai_doan=1,
                ten_sukien="Nhà nước Văn Lang ra đời",
                nam_dien_ra=-700,
                noi_dung_tom_tat="Vua Hùng dựng nước Văn Lang.",
            )
            ev2 = SuKien(
                id=102,
                id_giai_doan=2,
                ten_sukien="Chiến thắng Bạch Đằng",
                nam_dien_ra=938,
                noi_dung_tom_tat="Ngô Quyền đánh tan quân Nam Hán.",
            )
            ev3 = SuKien(
                id=103,
                id_giai_doan=2,
                ten_sukien="Đinh Bộ Lĩnh dẹp loạn 12 sứ quân",
                nam_dien_ra=968,
                noi_dung_tom_tat="Thống nhất đất nước, lập nhà Đinh.",
            )
            media = Media(
                id=1,
                id_sukien=102,
                loai_media="IMAGE",
                url_link="https://example.com/bach-dang.jpg",
                is_thumbnail=True,
            )
            progress = TienTrinhDoc(
                id_user=cls.user_id,
                id_sukien=102,
                toa_do_scroll=450,
                phan_tram_hoan_thanh=65.0,
                da_hoan_thanh=False,
            )
            db.add_all([user, era1, era2])
            db.flush()
            db.add_all([ev1, ev2, ev3])
            db.flush()
            db.add_all([media, progress])
            db.commit()

        port = _find_free_port()
        cls.base_url = f"http://127.0.0.1:{port}"
        config = uvicorn.Config(app_main.app, host="127.0.0.1", port=port, log_level="error")
        cls.server = uvicorn.Server(config)
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()

        deadline = time.time() + 10
        while not cls.server.started and time.time() < deadline:
            time.sleep(0.05)
        if not cls.server.started:
            raise RuntimeError("Uvicorn test server failed to start")

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(timeout=5)
        app_main.app.dependency_overrides.clear()

    def setUp(self):
        with self.QuizSession() as qdb:
            for row in qdb.query(app_main.DanhSachYeuThich).all() if hasattr(app_main, "DanhSachYeuThich") else []:
                qdb.delete(row)
            from database_config import DanhSachYeuThich
            qdb.query(DanhSachYeuThich).delete()
            qdb.commit()

    def test_toggle_bookmark_and_missing_event(self):
        # Toggle lần 1 -> thêm vào yêu thích
        res1 = requests.post(
            f"{self.base_url}/api/v1/bookmarks/toggle",
            json={"id_user": str(self.user_id), "id_sukien": 102},
            timeout=5,
        )
        self.assertEqual(res1.status_code, 200)
        body1 = res1.json()
        self.assertTrue(body1["is_bookmarked"])
        self.assertEqual(body1["id_sukien"], 102)

        # Kiểm tra status endpoint
        status_res = requests.get(
            f"{self.base_url}/api/v1/bookmarks/{self.user_id}/102",
            timeout=5,
        )
        self.assertEqual(status_res.status_code, 200)
        self.assertTrue(status_res.json()["is_bookmarked"])

        # Toggle lần 2 -> gỡ khỏi yêu thích
        res2 = requests.post(
            f"{self.base_url}/api/v1/bookmarks/toggle",
            json={"id_user": str(self.user_id), "id_sukien": 102},
            timeout=5,
        )
        self.assertEqual(res2.status_code, 200)
        self.assertFalse(res2.json()["is_bookmarked"])

        # Event không tồn tại -> 404
        res_404 = requests.post(
            f"{self.base_url}/api/v1/bookmarks/toggle",
            json={"id_user": str(self.user_id), "id_sukien": 99999},
            timeout=5,
        )
        self.assertEqual(res_404.status_code, 404)

    def test_idempotent_add_list_filter_and_delete(self):
        # Thêm idempotent lần 1 và lần 2
        r1 = requests.post(
            f"{self.base_url}/api/v1/bookmarks",
            json={"id_user": str(self.user_id), "id_sukien": 101},
            timeout=5,
        )
        self.assertEqual(r1.status_code, 201)
        self.assertFalse(r1.json()["already_exists"])

        r2 = requests.post(
            f"{self.base_url}/api/v1/bookmarks",
            json={"id_user": str(self.user_id), "id_sukien": 101},
            timeout=5,
        )
        self.assertEqual(r2.status_code, 201)
        self.assertTrue(r2.json()["already_exists"])

        # Thêm tiếp 102 và 103
        for ev_id in (102, 103):
            resp = requests.post(
                f"{self.base_url}/api/v1/bookmarks",
                json={"id_user": str(self.user_id), "id_sukien": ev_id},
                timeout=5,
            )
            self.assertEqual(resp.status_code, 201)

        # Kiểm tra phân trang page=1, limit=2
        list_res = requests.get(
            f"{self.base_url}/api/v1/bookmarks/{self.user_id}?page=1&limit=2",
            timeout=5,
        )
        self.assertEqual(list_res.status_code, 200)
        data = list_res.json()
        self.assertEqual(data["total_bookmarks"], 3)
        self.assertTrue(data["has_more"])
        self.assertEqual(len(data["bookmarks"]), 2)
        self.assertEqual(set(data["bookmarked_event_ids"]), {101, 102, 103})

        # Lọc theo giai đoạn 2
        era_res = requests.get(
            f"{self.base_url}/api/v1/bookmarks/{self.user_id}?era_id=2",
            timeout=5,
        )
        self.assertEqual(era_res.status_code, 200)
        era_data = era_res.json()
        self.assertEqual(era_data["total_bookmarks"], 2)
        self.assertEqual(set(era_data["bookmarked_event_ids"]), {102, 103})

        # Xóa 102 -> kiểm tra idempotent delete
        del1 = requests.delete(f"{self.base_url}/api/v1/bookmarks/{self.user_id}/102", timeout=5)
        self.assertEqual(del1.status_code, 200)
        self.assertTrue(del1.json()["deleted"])
        self.assertFalse(del1.json()["is_bookmarked"])

        del2 = requests.delete(f"{self.base_url}/api/v1/bookmarks/{self.user_id}/102", timeout=5)
        self.assertEqual(del2.status_code, 200)
        self.assertFalse(del2.json()["deleted"])

    def test_home_feed_guest_and_logged_in(self):
        # Guest mode
        guest_res = requests.get(f"{self.base_url}/api/v1/home", timeout=5)
        self.assertEqual(guest_res.status_code, 200)
        guest = guest_res.json()
        self.assertIsNone(guest["user_id"])
        self.assertEqual(len(guest["featured_eras"]), 2)
        self.assertEqual(guest["favorites"]["total_bookmarks"], 0)
        self.assertIsNone(guest["reading_summary"]["last_active_event"])

        # Bookmark sự kiện 102
        requests.post(
            f"{self.base_url}/api/v1/bookmarks",
            json={"id_user": str(self.user_id), "id_sukien": 102},
            timeout=5,
        )

        # User logged-in mode
        user_res = requests.get(f"{self.base_url}/api/v1/home/{self.user_id}", timeout=5)
        self.assertEqual(user_res.status_code, 200)
        home = user_res.json()
        self.assertEqual(home["user_id"], str(self.user_id))
        self.assertEqual(home["favorites"]["total_bookmarks"], 1)
        self.assertEqual(home["favorites"]["bookmarked_event_ids"], [102])
        self.assertEqual(home["favorites"]["items"][0]["thumbnail_url"], "https://example.com/bach-dang.jpg")
        last_ev = home["reading_summary"]["last_active_event"]
        self.assertIsNotNone(last_ev)
        self.assertEqual(last_ev["id_sukien"], 102)
        self.assertTrue(last_ev["is_bookmarked"])
        milestone_map = {m["id"]: m for m in home["milestone_events"]}
        self.assertTrue(milestone_map[102]["is_bookmarked"])
        self.assertFalse(milestone_map[101]["is_bookmarked"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
