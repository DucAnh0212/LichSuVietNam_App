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

if not getattr(PG_UUID, "_sqlite_compiled", False):
    @compiles(PG_UUID, "sqlite")
    def _compile_pg_uuid_sqlite(type_, compiler, **kw):
        return "CHAR(36)"

    @compiles(BigInteger, "sqlite")
    def _compile_bigint_sqlite(type_, compiler, **kw):
        return "INTEGER"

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
    PG_UUID._sqlite_compiled = True

import main as app_main
from database_config import (
    Base,
    CORE_TABLES,
    CauHoiOnTap,
    CauHoiQuiz,
    GiaiDoanLichSu,
    KetQuaQuiz,
    SuKien,
    TUNG_TABLES,
    User,
)
from etl.seed_quiz import seed_quiz_bank
from routers.quiz_comments import get_db as qc_get_db, get_quiz_db as qc_get_quiz_db


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class QuizPhase3ApiTests(unittest.TestCase):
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

        cls.user_id = uuid.uuid4()
        with cls.CoreSession() as db:
            user = User(
                id=cls.user_id,
                username="quiz_tester",
                email="quiz_tester@example.com",
                password_hash="hashed",
                ho_ten="Quiz Tester",
            )
            era1 = GiaiDoanLichSu(
                id=1,
                ten_giai_doan="Thời kỳ dựng nước",
                nam_bat_dau=-2879,
                nam_ket_thuc=-179,
            )
            era2 = GiaiDoanLichSu(
                id=2,
                ten_giai_doan="Thời kỳ Tự chủ & Nhà Ngô",
                nam_bat_dau=905,
                nam_ket_thuc=980,
            )
            ev1 = SuKien(id=101, id_giai_doan=1, ten_sukien="Nhà nước Văn Lang", nam_dien_ra=-700)
            ev2 = SuKien(id=102, id_giai_doan=2, ten_sukien="Chiến thắng Bạch Đằng của Ngô Quyền", nam_dien_ra=938)
            ev3 = SuKien(id=103, id_giai_doan=2, ten_sukien="Đinh Bộ Lĩnh dẹp loạn 12 sứ quân", nam_dien_ra=968)
            db.add_all([user, era1, era2])
            db.flush()
            db.add_all([ev1, ev2, ev3])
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
            qdb.query(KetQuaQuiz).delete()
            qdb.query(CauHoiQuiz).delete()
            qdb.query(CauHoiOnTap).delete()
            qdb.commit()

    def test_seed_quiz_bank_and_idempotency(self):
        with self.CoreSession() as db, self.QuizSession() as qdb:
            first_stats = seed_quiz_bank(db, qdb)
            self.assertGreater(first_stats["quiz_inserted"], 0)
            self.assertGreater(first_stats["review_inserted"], 0)

            second_stats = seed_quiz_bank(db, qdb)
            self.assertEqual(second_stats["quiz_inserted"], 0)
            self.assertEqual(second_stats["review_inserted"], 0)

            ev102_questions = qdb.query(CauHoiQuiz).filter(CauHoiQuiz.id_sukien == 102).all()
            self.assertGreaterEqual(len(ev102_questions), 2)

    def test_review_questions_filter_by_era_event_and_exclude_ids(self):
        with self.QuizSession() as qdb:
            qdb.add_all([
                CauHoiOnTap(
                    id=1, id_sukien=101, cau_hoi="Câu Văn Lang",
                    dap_an_a="A", dap_an_b="B", dap_an_c="C", dap_an_d="D", dap_an_dung="A",
                ),
                CauHoiOnTap(
                    id=2, id_sukien=102, cau_hoi="Câu Bạch Đằng",
                    dap_an_a="A", dap_an_b="B", dap_an_c="C", dap_an_d="D", dap_an_dung="B",
                ),
                CauHoiOnTap(
                    id=3, id_sukien=103, cau_hoi="Câu Đinh Bộ Lĩnh",
                    dap_an_a="A", dap_an_b="B", dap_an_c="C", dap_an_d="D", dap_an_dung="C",
                ),
            ])
            qdb.commit()

        # Lọc toàn bộ theo era_id=2
        res_era2 = requests.get(f"{self.base_url}/api/v1/cau-hoi-on-tap/all?era_id=2", timeout=5)
        self.assertEqual(res_era2.status_code, 200)
        era2_data = res_era2.json()
        self.assertEqual(era2_data["era_id"], 2)
        self.assertEqual(era2_data["total_questions"], 2)
        self.assertEqual({q["id"] for q in era2_data["questions"]}, {2, 3})

        # Era không tồn tại -> 404
        res_404 = requests.get(f"{self.base_url}/api/v1/cau-hoi-on-tap/all?era_id=99999", timeout=5)
        self.assertEqual(res_404.status_code, 404)

        # Random theo era_id=2 kèm exclude_ids=2 -> chỉ còn câu id=3
        res_rand = requests.get(
            f"{self.base_url}/api/v1/cau-hoi-on-tap/random?era_id=2&limit=5&exclude_ids=2",
            timeout=5,
        )
        self.assertEqual(res_rand.status_code, 200)
        rand_data = res_rand.json()
        self.assertEqual(rand_data["excluded_count"], 1)
        self.assertEqual([q["id"] for q in rand_data["questions"]], [3])

        # exclude_ids không hợp lệ -> 400
        res_bad = requests.get(
            f"{self.base_url}/api/v1/cau-hoi-on-tap/random?exclude_ids=1,abc",
            timeout=5,
        )
        self.assertEqual(res_bad.status_code, 400)

    def test_event_quiz_user_status_and_paginated_results(self):
        with self.QuizSession() as qdb:
            qdb.add(
                CauHoiQuiz(
                    id=10, id_sukien=102, cau_hoi="Ngô Quyền thắng trận năm nào?",
                    dap_an_a="938", dap_an_b="968", dap_an_c="981", dap_an_d="1010", dap_an_dung="A",
                )
            )
            qdb.commit()

        # Trước khi làm bài -> is_passed = False
        before_res = requests.get(
            f"{self.base_url}/api/v1/quiz/event/102?user_id={self.user_id}",
            timeout=5,
        )
        self.assertEqual(before_res.status_code, 200)
        before_data = before_res.json()
        self.assertEqual(before_data["total_questions"], 1)
        self.assertFalse(before_data["user_status"]["is_passed"])
        self.assertEqual(before_data["user_status"]["attempts_count"], 0)

        # Nộp 1 bài EVENT_QUIZ và 2 bài ON_TAP
        submissions = [
            {"id_user": str(self.user_id), "id_sukien": 102, "loai_quiz": "EVENT_QUIZ", "diem_so": 4, "tong_so_cau": 5},
            {"id_user": str(self.user_id), "id_sukien": None, "loai_quiz": "ON_TAP", "diem_so": 3, "tong_so_cau": 5},
            {"id_user": str(self.user_id), "id_sukien": None, "loai_quiz": "ON_TAP", "diem_so": 1, "tong_so_cau": 5},
        ]
        for payload in submissions:
            r = requests.post(f"{self.base_url}/api/v1/quiz/results", json=payload, timeout=5)
            self.assertEqual(r.status_code, 201)

        # Kiểm tra lại trạng thái trên event quiz 102
        after_res = requests.get(
            f"{self.base_url}/api/v1/quiz/event/102?user_id={self.user_id}",
            timeout=5,
        )
        self.assertEqual(after_res.status_code, 200)
        status_info = after_res.json()["user_status"]
        self.assertEqual(status_info["attempts_count"], 1)
        self.assertEqual(status_info["best_percentage"], 80.0)
        self.assertTrue(status_info["is_passed"])

        # Lọc kết quả theo loai_quiz=ON_TAP và phân trang
        res_p1 = requests.get(
            f"{self.base_url}/api/v1/quiz/results/{self.user_id}?loai_quiz=ON_TAP&page=1&limit=1",
            timeout=5,
        )
        self.assertEqual(res_p1.status_code, 200)
        p1 = res_p1.json()
        self.assertEqual(p1["loai_quiz"], "ON_TAP")
        self.assertEqual(p1["total_attempts"], 2)
        self.assertEqual(p1["passed_attempts"], 1)
        self.assertEqual(p1["best_percentage"], 60.0)
        self.assertTrue(p1["has_more"])
        self.assertEqual(len(p1["history"]), 1)

        # loai_quiz sai -> 400
        res_bad = requests.get(
            f"{self.base_url}/api/v1/quiz/results/{self.user_id}?loai_quiz=UNKNOWN",
            timeout=5,
        )
        self.assertEqual(res_bad.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)

