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
from auth_utils import create_access_token
from database_config import (
    Base,
    BinhLuan,
    CORE_TABLES,
    CauHoiOnTap,
    CauHoiQuiz,
    GiaiDoanLichSu,
    KetQuaQuiz,
    SuKien,
    TUNG_TABLES,
    ThongBao,
    TienTrinhQuiz,
    User,
)
from deps import reset_rate_limits
from routers.notifications import get_quiz_db as notif_get_quiz_db
from routers.quiz_comments import get_db as qc_get_db, get_quiz_db as qc_get_quiz_db


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ReplyNotificationsAndQuizProgressTests(unittest.TestCase):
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
        app_main.app.dependency_overrides[notif_get_quiz_db] = override_get_quiz_db

        cls.alice_id = uuid.uuid4()
        cls.bob_id = uuid.uuid4()
        cls.charlie_id = uuid.uuid4()
        with cls.CoreSession() as db:
            db.add_all([
                User(
                    id=cls.alice_id,
                    username="alice_vn",
                    email="alice@example.com",
                    password_hash="hashed",
                    ho_ten="Nguyễn An",
                ),
                User(
                    id=cls.bob_id,
                    username="bob_vn",
                    email="bob@example.com",
                    password_hash="hashed",
                    ho_ten="Trần Bình",
                ),
                User(
                    id=cls.charlie_id,
                    username="charlie_vn",
                    email="charlie@example.com",
                    password_hash="hashed",
                    ho_ten="Lê Chi",
                ),
                GiaiDoanLichSu(id=1, ten_giai_doan="Thời kỳ Tự chủ", nam_bat_dau=905, nam_ket_thuc=980),
            ])
            db.flush()
            db.add(SuKien(id=102, id_giai_doan=1, ten_sukien="Chiến thắng Bạch Đằng", nam_dien_ra=938))
            db.commit()

        cls.alice_hdr = {"Authorization": f"Bearer {create_access_token(cls.alice_id)[0]}"}
        cls.bob_hdr = {"Authorization": f"Bearer {create_access_token(cls.bob_id)[0]}"}
        cls.charlie_hdr = {"Authorization": f"Bearer {create_access_token(cls.charlie_id)[0]}"}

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
        reset_rate_limits()
        with self.QuizSession() as qdb:
            qdb.query(ThongBao).delete()
            qdb.query(BinhLuan).delete()
            qdb.query(TienTrinhQuiz).delete()
            qdb.query(KetQuaQuiz).delete()
            qdb.query(CauHoiQuiz).delete()
            qdb.query(CauHoiOnTap).delete()
            qdb.commit()

    def test_two_level_comment_reply_notifications_and_navigation(self):
        # 1. Alice tạo bình luận gốc #root
        r_root = requests.post(
            f"{self.base_url}/api/v1/comments",
            headers=self.alice_hdr,
            json={"id_sukien": 102, "noi_dung": "Ngô Quyền đánh bại quân Nam Hán năm 938."},
            timeout=5,
        )
        self.assertEqual(r_root.status_code, 201)
        root_cmt = r_root.json()["comment"]
        self.assertIsNone(root_cmt["parent_id"])
        self.assertIn("thoi_gian_hien_thi", root_cmt)

        # 2. Bob reply bình luận của Alice -> Alice nhận được 1 thông báo
        r_rep1 = requests.post(
            f"{self.base_url}/api/v1/comments/{root_cmt['id']}/reply",
            headers=self.bob_hdr,
            json={"noi_dung": "Chiến thuật đóng cọc rất xuất sắc"},
            timeout=5,
        )
        self.assertEqual(r_rep1.status_code, 201)
        rep1 = r_rep1.json()["comment"]
        self.assertEqual(rep1["parent_id"], root_cmt["id"])
        self.assertEqual(rep1["reply_to_name"], "Nguyễn An")

        # 3. Charlie reply vào bình luận con của Bob -> gom 2 cấp (parent_id vẫn về root_cmt.id) + Bob có thông báo
        r_rep2 = requests.post(
            f"{self.base_url}/api/v1/comments",
            headers=self.charlie_hdr,
            json={
                "id_sukien": 102,
                "parent_id": rep1["id"],
                "noi_dung": "Đúng rồi, lợi dụng thủy triều lên xuống!",
            },
            timeout=5,
        )
        self.assertEqual(r_rep2.status_code, 201)
        rep2 = r_rep2.json()["comment"]
        self.assertEqual(rep2["parent_id"], root_cmt["id"])
        self.assertEqual(rep2["reply_to_name"], "Trần Bình")

        # 4. Alice tự reply bình luận của chính mình -> KHÔNG tạo thông báo cho bản thân
        r_self = requests.post(
            f"{self.base_url}/api/v1/comments",
            headers=self.alice_hdr,
            json={"id_sukien": 102, "parent_id": root_cmt["id"], "noi_dung": "Bổ sung thêm ý"},
            timeout=5,
        )
        self.assertEqual(r_self.status_code, 201)

        # Bob sửa lại nội dung reply bằng PUT/PATCH -> đồng bộ luôn nội dung thông báo của Alice
        r_edit_rep = requests.patch(
            f"{self.base_url}/api/v1/comments/{rep1['id']}",
            headers=self.bob_hdr,
            json={"noi_dung": "Chiến thuật đóng cọc gỗ rất xuất sắc (đã sửa)"},
            timeout=5,
        )
        self.assertEqual(r_edit_rep.status_code, 200)
        self.assertEqual(
            r_edit_rep.json()["comment"]["noi_dung"],
            "Chiến thuật đóng cọc gỗ rất xuất sắc (đã sửa)",
        )
        # Người khác sửa hộ -> 403
        self.assertEqual(
            requests.put(
                f"{self.base_url}/api/v1/comments/{rep1['id']}",
                headers=self.charlie_hdr,
                json={"noi_dung": "Sửa trộm"},
                timeout=5,
            ).status_code,
            403,
        )

        # Kiểm tra hộp thư thông báo của Alice & Bob
        alice_notifs = requests.get(
            f"{self.base_url}/api/v1/notifications/{self.alice_id}",
            headers=self.alice_hdr,
            timeout=5,
        )
        self.assertEqual(alice_notifs.status_code, 200)
        a_data = alice_notifs.json()
        self.assertEqual(a_data["unread_count"], 1)
        self.assertEqual(
            a_data["notifications"][0]["display_text"],
            "Trần Bình-Chiến thuật đóng cọc gỗ rất xuất sắc (đã sửa)",
        )
        self.assertEqual(
            a_data["notifications"][0]["target"],
            {
                "event_id": 102,
                "parent_comment_id": root_cmt["id"],
                "comment_id": rep1["id"],
            },
        )

        bob_notifs = requests.get(
            f"{self.base_url}/api/v1/notifications/{self.bob_id}",
            headers=self.bob_hdr,
            timeout=5,
        ).json()
        self.assertEqual(bob_notifs["unread_count"], 1)
        self.assertEqual(
            bob_notifs["notifications"][0]["display_text"],
            "Lê Chi-Đúng rồi, lợi dụng thủy triều lên xuống!",
        )
        bob_notif_id = bob_notifs["notifications"][0]["id"]
        target = bob_notifs["notifications"][0]["target"]

        # IDOR check: Alice không được đọc/đánh dấu thông báo của Bob
        self.assertEqual(
            requests.patch(
                f"{self.base_url}/api/v1/notifications/{bob_notif_id}/read",
                headers=self.alice_hdr,
                timeout=5,
            ).status_code,
            403,
        )

        # Bob bấm thông báo -> đánh dấu đã đọc + gọi focus_comment_id để nhảy đúng trang bình luận
        r_mark = requests.patch(
            f"{self.base_url}/api/v1/notifications/{bob_notif_id}/read",
            headers=self.bob_hdr,
            timeout=5,
        )
        self.assertEqual(r_mark.status_code, 200)
        self.assertTrue(r_mark.json()["notification"]["is_read"])

        # Tạo thêm 1 bình luận gốc mới hơn để đẩy root_cmt sang trang 2 (với limit=1)
        requests.post(
            f"{self.base_url}/api/v1/comments",
            headers=self.alice_hdr,
            json={"id_sukien": 102, "noi_dung": "Bình luận mới nhất"},
            timeout=5,
        )

        r_focus = requests.get(
            f"{self.base_url}/api/v1/comments/event/{target['event_id']}?limit=1&focus_comment_id={target['comment_id']}",
            headers=self.bob_hdr,
            timeout=5,
        )
        self.assertEqual(r_focus.status_code, 200)
        focus_data = r_focus.json()
        self.assertEqual(focus_data["page"], 2)
        self.assertEqual(focus_data["total_root_comments"], 2)
        self.assertEqual(focus_data["total_comments"], 5)
        self.assertEqual(focus_data["comments"][0]["id"], root_cmt["id"])
        self.assertEqual(focus_data["comments"][0]["reply_count"], 3)
        self.assertEqual(
            [r["id"] for r in focus_data["comments"][0]["replies"]],
            [rep1["id"], rep2["id"], r_self.json()["comment"]["id"]],
        )

        # Xóa comment gốc -> cascade xóa replies & notifications liên quan
        r_del = requests.delete(
            f"{self.base_url}/api/v1/comments/{root_cmt['id']}",
            headers=self.alice_hdr,
            timeout=5,
        )
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(
            requests.get(
                f"{self.base_url}/api/v1/notifications/{self.bob_id}",
                headers=self.bob_hdr,
                timeout=5,
            ).json()["total_notifications"],
            0,
        )

    def test_quiz_progress_resume_for_event_and_review_modes(self):
        with self.QuizSession() as qdb:
            qdb.add_all([
                CauHoiQuiz(
                    id=11, id_sukien=102, cau_hoi="Câu sự kiện 1",
                    dap_an_a="A", dap_an_b="B", dap_an_c="C", dap_an_d="D", dap_an_dung="A",
                ),
                CauHoiQuiz(
                    id=12, id_sukien=102, cau_hoi="Câu sự kiện 2",
                    dap_an_a="A", dap_an_b="B", dap_an_c="C", dap_an_d="D", dap_an_dung="B",
                ),
                CauHoiOnTap(
                    id=21, id_sukien=102, cau_hoi="Câu ôn tập 1",
                    dap_an_a="A", dap_an_b="B", dap_an_c="C", dap_an_d="D", dap_an_dung="C",
                ),
                CauHoiOnTap(
                    id=22, id_sukien=102, cau_hoi="Câu ôn tập 2",
                    dap_an_a="A", dap_an_b="B", dap_an_c="C", dap_an_d="D", dap_an_dung="D",
                ),
            ])
            qdb.commit()

        # 1. Lưu tiến trình Quiz sự kiện ở câu thứ 2 (current_index = 1) rồi giả lập bấm Back
        r_save_ev = requests.put(
            f"{self.base_url}/api/v1/quiz/progress",
            headers=self.alice_hdr,
            json={
                "loai_quiz": "EVENT_QUIZ",
                "id_sukien": 102,
                "current_index": 1,
                "tong_so_cau": 2,
                "question_ids": [11, 12],
                "answers": {"11": "A"},
            },
            timeout=5,
        )
        self.assertEqual(r_save_ev.status_code, 200)
        self.assertEqual(r_save_ev.json()["current_index"], 1)

        # Kiểm tra endpoint chi tiết quiz sự kiện báo có tiến độ dở dang
        ev_quiz = requests.get(
            f"{self.base_url}/api/v1/quiz/event/102",
            headers=self.alice_hdr,
            timeout=5,
        ).json()
        self.assertTrue(ev_quiz["in_progress"]["has_progress"])
        self.assertEqual(ev_quiz["in_progress"]["current_index"], 1)
        self.assertEqual(ev_quiz["in_progress"]["answered_count"], 1)

        # Quay lại làm tiếp -> lấy đúng câu hỏi & câu trả lời đã chọn
        r_resume_ev = requests.get(
            f"{self.base_url}/api/v1/quiz/progress?loai_quiz=EVENT_QUIZ&event_id=102",
            headers=self.alice_hdr,
            timeout=5,
        )
        self.assertEqual(r_resume_ev.status_code, 200)
        resume_ev = r_resume_ev.json()
        self.assertTrue(resume_ev["has_progress"])
        self.assertEqual(resume_ev["current_index"], 1)
        self.assertEqual(resume_ev["answers"], {"11": "A"})
        self.assertEqual([q["id"] for q in resume_ev["questions"]], [11, 12])

        # 2. Lưu tiến trình Câu hỏi ôn tập (random theo thứ tự [22, 21]) -> Back rồi vào lại giữ đúng thứ tự [22, 21]
        r_save_rev = requests.post(
            f"{self.base_url}/api/v1/quiz/progress",
            headers=self.alice_hdr,
            json={
                "loai_quiz": "ON_TAP",
                "scope_key": "review:random",
                "current_index": 1,
                "tong_so_cau": 2,
                "question_ids": [22, 21],
                "answers": {"22": "D"},
            },
            timeout=5,
        )
        self.assertEqual(r_save_rev.status_code, 200)

        r_resume_rev = requests.get(
            f"{self.base_url}/api/v1/quiz/progress/{self.alice_id}?loai_quiz=ON_TAP&scope_key=review:random",
            headers=self.alice_hdr,
            timeout=5,
        ).json()
        self.assertTrue(r_resume_rev["has_progress"])
        self.assertEqual(r_resume_rev["current_index"], 1)
        self.assertEqual([q["id"] for q in r_resume_rev["questions"]], [22, 21])
        self.assertEqual(r_resume_rev["answers"], {"22": "D"})

        # 3. Nộp bài hoàn tất EVENT_QUIZ -> tự động xóa tiến trình đang dở của event 102 (không ảnh hưởng ON_TAP)
        r_submit = requests.post(
            f"{self.base_url}/api/v1/quiz/results",
            headers=self.alice_hdr,
            json={"id_sukien": 102, "loai_quiz": "EVENT_QUIZ", "diem_so": 2, "tong_so_cau": 2},
            timeout=5,
        )
        self.assertEqual(r_submit.status_code, 201)

        after_submit = requests.get(
            f"{self.base_url}/api/v1/quiz/progress?loai_quiz=EVENT_QUIZ&event_id=102",
            headers=self.alice_hdr,
            timeout=5,
        ).json()
        self.assertFalse(after_submit["has_progress"])

        # Xóa chủ động tiến trình ON_TAP bằng DELETE
        r_reset = requests.delete(
            f"{self.base_url}/api/v1/quiz/progress?loai_quiz=ON_TAP&scope_key=review:random",
            headers=self.alice_hdr,
            timeout=5,
        )
        self.assertEqual(r_reset.status_code, 200)
        self.assertTrue(r_reset.json()["deleted"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

