import asyncio
import base64
import gzip
import json
import os
import sys
import unittest
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import quote, urlsplit

# Đảm bảo import trực tiếp từ thư mục be/ và không tự động chạm Supabase
BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BE_DIR not in sys.path:
    sys.path.insert(0, BE_DIR)

os.environ["SKIP_AUTO_CREATE_TABLES"] = "1"
os.environ["JWT_SECRET_KEY"] = "unit-test-jwt-secret-key-minimum-32-chars-ok"
os.environ.pop("TRUST_PROXY_HEADERS", None)

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import auth_utils
import deps
import main as main_module
from database_config import (
    Base,
    CORE_TABLES,
    CauHoiOnTap,
    CauHoiQuiz,
    GiaiDoanLichSu,
    LienKetSuKien,
    Media,
    SuKien,
    TUNG_TABLES,
    User,
)
from routers import home_context as home_context_module


@dataclass
class ASGIResponse:
    status_code: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        raw = self.body
        if self.headers.get("content-encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8"))


class ASGIClient:
    """Client ASGI nhẹ dùng thuần stdlib (không cần httpx), chạy trọn vòng middleware của FastAPI."""

    def __init__(self, asgi_app):
        self.app = asgi_app

    def request(
        self,
        method: str,
        url: str,
        *,
        json_body: Optional[dict] = None,
        headers: Optional[dict[str, str]] = None,
        client_host: str = "127.0.0.1",
    ) -> ASGIResponse:
        split = urlsplit(url)
        body_bytes = b""
        req_headers = [(b"host", b"testserver")]
        if json_body is not None:
            body_bytes = json.dumps(json_body).encode("utf-8")
            req_headers.append((b"content-type", b"application/json"))
            req_headers.append((b"content-length", str(len(body_bytes)).encode("ascii")))
        if headers:
            for k, v in headers.items():
                req_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))

        encoded_query = quote(split.query, safe="=&%+-._~").encode("ascii")
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": split.path,
            "raw_path": split.path.encode("utf-8"),
            "query_string": encoded_query,
            "headers": req_headers,
            "client": (client_host, 50000),
            "server": ("testserver", 80),
        }

        async def _run():
            sent_body = False
            status_code = 500
            resp_headers: dict[str, str] = {}
            chunks: list[bytes] = []

            async def receive():
                nonlocal sent_body
                if not sent_body:
                    sent_body = True
                    return {"type": "http.request", "body": body_bytes, "more_body": False}
                return {"type": "http.disconnect"}

            async def send(message):
                nonlocal status_code
                if message["type"] == "http.response.start":
                    status_code = message["status"]
                    for k, v in message.get("headers", []):
                        resp_headers[k.decode("latin-1").lower()] = v.decode("latin-1")
                elif message["type"] == "http.response.body":
                    chunks.append(message.get("body", b""))

            await self.app(scope, receive, send)
            return ASGIResponse(status_code=status_code, headers=resp_headers, body=b"".join(chunks))

        return asyncio.run(_run())


class BackendAPISecurityTests(unittest.TestCase):
    def setUp(self):
        self.orig_enforce_jwt = os.environ.get("AUTH_ENFORCE_JWT")
        os.environ["AUTH_ENFORCE_JWT"] = "1"

        self.core_engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.quiz_engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.core_engine, tables=CORE_TABLES)
        Base.metadata.create_all(bind=self.quiz_engine, tables=TUNG_TABLES)

        self.orig_session_local = deps.SessionLocal
        self.orig_quiz_session_local = deps.QuizSessionLocal
        deps.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.core_engine)
        deps.QuizSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.quiz_engine)

        deps.reset_rate_limits()
        deps.invalidate_shared_caches()
        home_context_module.clear_era_context_cache()
        main_module.clear_offline_pack_cache()
        auth_utils.clear_revoked_tokens()

        self.client = ASGIClient(main_module.app)
        self._seed_sample_data()

    def tearDown(self):
        if self.orig_enforce_jwt is None:
            os.environ.pop("AUTH_ENFORCE_JWT", None)
        else:
            os.environ["AUTH_ENFORCE_JWT"] = self.orig_enforce_jwt
        deps.SessionLocal = self.orig_session_local
        deps.QuizSessionLocal = self.orig_quiz_session_local
        self.core_engine.dispose()
        self.quiz_engine.dispose()

    def _seed_sample_data(self):
        db = deps.SessionLocal()
        qdb = deps.QuizSessionLocal()
        try:
            era_1 = GiaiDoanLichSu(
                id=1,
                ten_giai_doan="Kháng chiến chống Pháp (VNDCCH)",
                nam_bat_dau=1945,
                nam_ket_thuc=1954,
                loai_hinh="CHIEN_TRANH",
                mo_ta_ngan="Từ Cách mạng Tháng Tám đến Điện Biên Phủ.",
            )
            era_2 = GiaiDoanLichSu(
                id=2,
                ten_giai_doan="Kháng chiến chống Mỹ cứu nước",
                nam_bat_dau=1954,
                nam_ket_thuc=1975,
                loai_hinh="CHIEN_TRANH",
                mo_ta_ngan="Giai đoạn đấu tranh thống nhất đất nước.",
            )
            db.add_all([era_1, era_2])
            db.flush()

            ev0 = SuKien(
                id=100,
                id_giai_doan=1,
                ten_sukien="Chiến dịch Biên giới (1950)",
                nam_dien_ra=1950,
                thang_dien_ra=9,
                ngay_dien_ra=16,
                noi_dung_tom_tat="Chiến dịch mở thông biên giới Việt - Trung.",
                noi_dung_chi_tiet="Thắng lợi năm 1950 tạo đà cho Chiến dịch Điện Biên Phủ.",
            )
            ev1 = SuKien(
                id=101,
                id_giai_doan=1,
                ten_sukien="Trận Bạch Đằng (938)",
                nam_dien_ra=938,
                thang_dien_ra=11,
                ngay_dien_ra=None,
                noi_dung_tom_tat="Chiến thắng lịch sử trên sông Bạch Đằng.",
                noi_dung_chi_tiet="Chiến thắng lẫy lừng mở ra kỷ nguyên độc lập.",
            )
            ev2 = SuKien(
                id=102,
                id_giai_doan=1,
                ten_sukien="Chiến dịch Điện Biên Phủ",
                nam_dien_ra=1954,
                thang_dien_ra=5,
                ngay_dien_ra=7,
                noi_dung_tom_tat="Chiến thắng quyết định kết thúc kháng chiến chống Pháp.",
                noi_dung_chi_tiet=(
                    "Mở đầu tiếp nối Chiến dịch Biên giới (1950) trong kháng chiến chống Pháp.\n\n"
                    "== Chiến dịch Biên giới (1950) trong ký ức ==\n\n"
                    "Diễn biến chính của chiến dịch kéo dài 56 ngày đêm.\n\n"
                    "[[IMAGE:https://cdn.example.com/dbp.jpg|Cờ chiến thắng]]"
                ),
            )
            ev3 = SuKien(
                id=103,
                id_giai_doan=2,
                ten_sukien="Hội nghị sau Genève",
                nam_dien_ra=1954,
                thang_dien_ra=9,
                ngay_dien_ra=1,
                noi_dung_tom_tat="Bước chuyển sang giai đoạn chống Mỹ.",
                noi_dung_chi_tiet="Nội dung chi tiết giai đoạn mới.",
            )
            ev4 = SuKien(
                id=104,
                id_giai_doan=2,
                ten_sukien="Chiến dịch Hồ Chí Minh",
                nam_dien_ra=1975,
                thang_dien_ra=4,
                ngay_dien_ra=30,
                noi_dung_tom_tat="Đại thắng mùa Xuân 1975 thống nhất đất nước.",
                noi_dung_chi_tiet="Chi tiết chiến dịch Hồ Chí Minh lịch sử.",
            )
            db.add_all([ev0, ev1, ev2, ev3, ev4])
            db.flush()

            db.add_all([
                Media(
                    id_sukien=102,
                    loai_media="IMAGE",
                    url_link="https://cdn.example.com/dbp_thumb.jpg",
                    tieu_de="Điện Biên Phủ",
                    is_thumbnail=True,
                ),
                Media(
                    id_sukien=104,
                    loai_media="IMAGE",
                    url_link="https://cdn.example.com/hcm_thumb.jpg",
                    tieu_de="30/4/1975",
                    is_thumbnail=True,
                ),
                # Liên kết 2 chiều hợp lệ (1950 <-> 1954)
                LienKetSuKien(id_sukien_goc=102, id_sukien_lien_quan=100, loai_lien_ket="TIEN_DE"),
                LienKetSuKien(id_sukien_goc=100, id_sukien_lien_quan=102, loai_lien_ket="KET_QUA"),
                # Liên kết nhiễu Navbox cách > 1000 năm (1954 -> 938) phải bị lọc bỏ khỏi causal_flow & offline-pack
                LienKetSuKien(id_sukien_goc=102, id_sukien_lien_quan=101, loai_lien_ket="TIEN_DE"),
                LienKetSuKien(id_sukien_goc=102, id_sukien_lien_quan=104, loai_lien_ket="KET_QUA"),
            ])
            db.commit()

            qdb.add_all([
                CauHoiQuiz(
                    id=1,
                    id_sukien=102,
                    cau_hoi="Chiến dịch Điện Biên Phủ kết thúc ngày nào?",
                    dap_an_a="7/5/1954",
                    dap_an_b="30/4/1975",
                    dap_an_c="2/9/1945",
                    dap_an_d="19/8/1945",
                    dap_an_dung="A",
                    giai_thich="Toàn thắng ngày 7/5/1954.",
                ),
                CauHoiOnTap(
                    id=11,
                    id_sukien=102,
                    cau_hoi="Ai chỉ huy chiến dịch Điện Biên Phủ?",
                    dap_an_a="Võ Nguyên Giáp",
                    dap_an_b="Ngô Quyền",
                    dap_an_c="Trần Hưng Đạo",
                    dap_an_d="Lý Thường Kiệt",
                    dap_an_dung="A",
                    giai_thich="Đại tướng Võ Nguyên Giáp.",
                ),
                CauHoiOnTap(
                    id=12,
                    id_sukien=104,
                    cau_hoi="Chiến dịch Hồ Chí Minh toàn thắng năm nào?",
                    dap_an_a="1954",
                    dap_an_b="1968",
                    dap_an_c="1973",
                    dap_an_d="1975",
                    dap_an_dung="D",
                    giai_thich="Ngày 30/4/1975.",
                ),
            ])
            qdb.commit()
        finally:
            db.close()
            qdb.close()

    def _register_user(self, username: str, email: str, password: str = "Secret123!", client_host: str = "10.0.0.1") -> dict:
        resp = self.client.request(
            "POST",
            "/api/v1/auth/register",
            json_body={"username": username, "email": email, "password": password, "ho_ten": f"Name {username}"},
            client_host=client_host,
        )
        self.assertEqual(resp.status_code, 201, resp.body.decode("utf-8"))
        return resp.json()

    # 1. XÁC THỰC PHIÊN JWT, REFRESH ROTATION, LOGOUT & CHỐNG GIẢ MẠO
    def test_auth_session_lifecycle_and_token_hardening(self):
        reg = self._register_user("alice", "alice@example.com")
        self.assertEqual(reg["token_type"], "bearer")
        self.assertTrue(reg["access_token"])
        self.assertTrue(reg["refresh_token"])

        # Đăng ký trùng -> 400
        dup = self.client.request(
            "POST",
            "/api/v1/auth/register",
            json_body={"username": "ALICE", "email": "other@example.com", "password": "Secret123!"},
        )
        self.assertEqual(dup.status_code, 400)

        # Kiểm tra /auth/me và /auth/session/{id} với token hợp lệ
        auth_hdr = {"Authorization": f"Bearer {reg['access_token']}"}
        me_resp = self.client.request("GET", "/api/v1/auth/me", headers=auth_hdr)
        self.assertEqual(me_resp.status_code, 200)
        self.assertEqual(me_resp.json()["user_id"], reg["user_id"])

        sess_resp = self.client.request("GET", f"/api/v1/auth/session/{reg['user_id']}", headers=auth_hdr)
        self.assertEqual(sess_resp.status_code, 200)
        self.assertTrue(sess_resp.json()["valid"])

        # Không có token -> 401 (chặn lộ email/role cũ)
        no_auth = self.client.request("GET", f"/api/v1/auth/session/{reg['user_id']}")
        self.assertEqual(no_auth.status_code, 401)

        # Token bị sửa payload -> 401
        parts = reg["access_token"].split(".")
        tampered = f"{parts[0]}.{parts[1]}x.{parts[2]}"
        self.assertEqual(
            self.client.request("GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code,
            401,
        )

        # Tấn công alg=none -> 401
        none_hdr = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
        none_tok = f"{none_hdr}.{parts[1]}."
        self.assertEqual(
            self.client.request("GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {none_tok}"}).status_code,
            401,
        )

        # Dùng refresh token làm access token -> 401
        self.assertEqual(
            self.client.request("GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {reg['refresh_token']}"}).status_code,
            401,
        )

        # Dùng access token gọi /auth/refresh -> 401
        self.assertEqual(
            self.client.request("POST", "/api/v1/auth/refresh", json_body={"refresh_token": reg["access_token"]}).status_code,
            401,
        )

        # Refresh hợp lệ -> cấp cặp mới & thu hồi refresh cũ (chống replay)
        ref_resp = self.client.request("POST", "/api/v1/auth/refresh", json_body={"refresh_token": reg["refresh_token"]})
        self.assertEqual(ref_resp.status_code, 200)
        ref_data = ref_resp.json()
        self.assertNotEqual(ref_data["refresh_token"], reg["refresh_token"])

        replay_resp = self.client.request("POST", "/api/v1/auth/refresh", json_body={"refresh_token": reg["refresh_token"]})
        self.assertEqual(replay_resp.status_code, 401)

        # Đăng xuất -> thu hồi cả access lẫn refresh mới
        logout_hdr = {"Authorization": f"Bearer {ref_data['access_token']}"}
        lo_resp = self.client.request(
            "POST",
            "/api/v1/auth/logout",
            headers=logout_hdr,
            json_body={"refresh_token": ref_data["refresh_token"]},
        )
        self.assertEqual(lo_resp.status_code, 200)
        self.assertEqual(self.client.request("GET", "/api/v1/auth/me", headers=logout_hdr).status_code, 401)
        self.assertEqual(
            self.client.request("POST", "/api/v1/auth/refresh", json_body={"refresh_token": ref_data["refresh_token"]}).status_code,
            401,
        )

        # Tài khoản bị khóa -> login 403 & token đang có bị chặn 403
        login_ok = self.client.request("POST", "/api/v1/auth/login", json_body={"username": "alice", "password": "Secret123!"})
        self.assertEqual(login_ok.status_code, 200)
        fresh_hdr = {"Authorization": f"Bearer {login_ok.json()['access_token']}"}

        db = deps.SessionLocal()
        try:
            u = db.query(User).filter(User.username == "alice").first()
            u.is_active = False
            db.commit()
        finally:
            db.close()

        self.assertEqual(
            self.client.request("POST", "/api/v1/auth/login", json_body={"username": "alice", "password": "Secret123!"}).status_code,
            403,
        )
        self.assertEqual(self.client.request("GET", "/api/v1/auth/me", headers=fresh_hdr).status_code, 403)

    # 2. CHẶN IDOR TRÊN MỌI ENDPOINT RIÊNG TƯ & CÁ NHÂN HÓA
    def test_idor_blocked_across_all_user_endpoints(self):
        alice = self._register_user("alice2", "alice2@example.com")
        bob = self._register_user("bob2", "bob2@example.com")
        alice_hdr = {"Authorization": f"Bearer {alice['access_token']}"}
        bob_hdr = {"Authorization": f"Bearer {bob['access_token']}"}

        # Alice tạo bình luận, bookmark, tiến trình đọc, kết quả quiz
        c_resp = self.client.request(
            "POST", "/api/v1/comments", headers=alice_hdr,
            json_body={"id_sukien": 102, "noi_dung": "Bài viết rất hay!"},
        )
        self.assertEqual(c_resp.status_code, 201)
        comment_id = c_resp.json()["comment"]["id"]
        self.assertTrue(c_resp.json()["comment"]["is_owner"])

        self.assertEqual(
            self.client.request("POST", "/api/v1/bookmarks/toggle", headers=alice_hdr, json_body={"id_sukien": 102}).status_code,
            200,
        )
        self.assertEqual(
            self.client.request(
                "POST", "/api/v1/reading-progress", headers=alice_hdr,
                json_body={"id_sukien": 102, "toa_do_scroll": 400, "phan_tram_hoan_thanh": 50.0, "da_hoan_thanh": False},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.request(
                "POST", "/api/v1/quiz/results", headers=alice_hdr,
                json_body={"id_sukien": 102, "loai_quiz": "EVENT_QUIZ", "diem_so": 4, "tong_so_cau": 5},
            ).status_code,
            201,
        )

        # Diễn đàn công khai: Alice thấy is_owner=True, Bob thấy is_owner=False
        forum_bob = self.client.request("GET", "/api/v1/comments/forum", headers=bob_hdr)
        self.assertEqual(forum_bob.status_code, 200)
        self.assertFalse(forum_bob.json()["comments"][0]["is_owner"])

        # Bob cố truy cập/sửa/xóa tài nguyên của Alice bằng UUID của Alice -> toàn bộ bị chặn 403!
        alice_id = alice["user_id"]
        self.assertEqual(self.client.request("GET", f"/api/v1/auth/session/{alice_id}", headers=bob_hdr).status_code, 403)
        self.assertEqual(self.client.request("GET", f"/api/v1/reading-progress/{alice_id}/summary", headers=bob_hdr).status_code, 403)
        self.assertEqual(self.client.request("GET", f"/api/v1/reading-progress/{alice_id}/102", headers=bob_hdr).status_code, 403)
        self.assertEqual(
            self.client.request(
                "POST", "/api/v1/reading-progress", headers=bob_hdr,
                json_body={"id_user": alice_id, "id_sukien": 102, "toa_do_scroll": 0, "phan_tram_hoan_thanh": 0.0, "da_hoan_thanh": False},
            ).status_code,
            403,
        )
        self.assertEqual(self.client.request("GET", f"/api/v1/bookmarks/{alice_id}", headers=bob_hdr).status_code, 403)
        self.assertEqual(
            self.client.request("POST", "/api/v1/bookmarks/toggle", headers=bob_hdr, json_body={"id_user": alice_id, "id_sukien": 102}).status_code,
            403,
        )
        self.assertEqual(self.client.request("GET", f"/api/v1/quiz/results/{alice_id}", headers=bob_hdr).status_code, 403)
        self.assertEqual(
            self.client.request(
                "POST", "/api/v1/quiz/results", headers=bob_hdr,
                json_body={"id_user": alice_id, "id_sukien": 102, "loai_quiz": "EVENT_QUIZ", "diem_so": 0, "tong_so_cau": 5},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.request("PUT", f"/api/v1/comments/{comment_id}", headers=bob_hdr, json_body={"noi_dung": "Hack"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.request("DELETE", f"/api/v1/comments/{comment_id}?user_id={alice_id}", headers=bob_hdr).status_code,
            403,
        )
        self.assertEqual(
            self.client.request("DELETE", f"/api/v1/comments/{comment_id}", headers=bob_hdr).status_code,
            403,
        )

        # Các endpoint công khai nhưng cố rình user_id người khác -> 401 (khách) hoặc 403 (user khác)
        for path in (
            f"/api/v1/home/feed?user_id={alice_id}",
            f"/api/v1/timeline/overview?user_id={alice_id}",
            f"/api/v1/timeline/stream?user_id={alice_id}",
            f"/api/v1/events/102?user_id={alice_id}",
        ):
            self.assertEqual(self.client.request("GET", path).status_code, 401, path)
            self.assertEqual(self.client.request("GET", path, headers=bob_hdr).status_code, 403, path)
            self.assertEqual(self.client.request("GET", path, headers=alice_hdr).status_code, 200, path)

        # Khách không truyền user_id vẫn đọc bình thường
        self.assertEqual(self.client.request("GET", "/api/v1/home/feed").status_code, 200)

    # 3. TIẾN ĐỘ ĐỌC GIỮ TRẠNG THÁI HOÀN THÀNH + THỐNG NHẤT ĐẾM + QUIZ AGGREGATE
    def test_reading_progress_sticky_completion_and_quiz_validation(self):
        user = self._register_user("learner", "learner@example.com")
        hdr = {"Authorization": f"Bearer {user['access_token']}"}
        uid = user["user_id"]

        # Đọc xong sự kiện 102
        r1 = self.client.request(
            "POST", "/api/v1/reading-progress", headers=hdr,
            json_body={"id_sukien": 102, "toa_do_scroll": 4000, "phan_tram_hoan_thanh": 100.0, "da_hoan_thanh": True},
        )
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()["da_hoan_thanh"])

        # Mở lại sự kiện 102 từ đầu (da_hoan_thanh=False) -> KHÔNG được khóa lại quiz_unlocked
        r2 = self.client.request(
            "POST", "/api/v1/reading-progress", headers=hdr,
            json_body={"id_sukien": 102, "toa_do_scroll": 50, "phan_tram_hoan_thanh": 5.0, "da_hoan_thanh": False},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["da_hoan_thanh"])
        self.assertTrue(r2.json()["quiz_unlocked"])

        # Thêm 1 sự kiện 0% (chưa đọc) và 1 sự kiện 45% (đang đọc dở)
        self.client.request(
            "POST", "/api/v1/reading-progress", headers=hdr,
            json_body={"id_sukien": 101, "toa_do_scroll": 0, "phan_tram_hoan_thanh": 0.0, "da_hoan_thanh": False},
        )
        self.client.request(
            "POST", "/api/v1/reading-progress", headers=hdr,
            json_body={"id_sukien": 104, "toa_do_scroll": 1200, "phan_tram_hoan_thanh": 45.0, "da_hoan_thanh": False},
        )

        summary = self.client.request("GET", f"/api/v1/reading-progress/{uid}/summary", headers=hdr).json()
        feed = self.client.request("GET", "/api/v1/home/feed", headers=hdr).json()
        self.assertEqual(summary["completed_events"], 1)
        self.assertEqual(summary["in_progress_events"], 1)
        self.assertEqual(feed["stats"]["read_events_count"], summary["completed_events"])
        self.assertEqual(feed["stats"]["in_progress_events_count"], summary["in_progress_events"])

        # Quiz result validation: EVENT_QUIZ thiếu id_sukien -> 400; sự kiện không tồn tại -> 404
        self.assertEqual(
            self.client.request(
                "POST", "/api/v1/quiz/results", headers=hdr,
                json_body={"loai_quiz": "EVENT_QUIZ", "diem_so": 2, "tong_so_cau": 5},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.request(
                "POST", "/api/v1/quiz/results", headers=hdr,
                json_body={"id_sukien": 99999, "loai_quiz": "EVENT_QUIZ", "diem_so": 2, "tong_so_cau": 5},
            ).status_code,
            404,
        )

        # Lưu 3 lần làm bài và kiểm tra thống kê SQL aggregate + limit=2
        for score in (2, 4, 5):
            resp = self.client.request(
                "POST", "/api/v1/quiz/results", headers=hdr,
                json_body={"id_sukien": 102, "loai_quiz": "EVENT_QUIZ", "diem_so": score, "tong_so_cau": 5},
            )
            self.assertEqual(resp.status_code, 201)

        q_stats = self.client.request("GET", f"/api/v1/quiz/results/{uid}?limit=2", headers=hdr).json()
        self.assertEqual(q_stats["total_attempts"], 3)
        self.assertEqual(q_stats["passed_attempts"], 2)
        self.assertEqual(q_stats["best_percentage"], 100.0)
        self.assertEqual(q_stats["completed_event_ids"], [102])
        self.assertEqual(len(q_stats["history"]), 2)

    # 4. RATE LIMIT CHỐNG GIẢ MẠO X-FORWARDED-FOR & SECURITY HEADERS
    def test_rate_limit_ignores_spoofed_xff_and_sets_security_headers(self):
        # Gửi 16 lần login sai với X-Forwarded-For khác nhau từ cùng client_host -> lần 16 phải trả 429
        for i in range(15):
            r = self.client.request(
                "POST",
                "/api/v1/auth/login",
                json_body={"username": "nobody", "password": "wrong"},
                headers={"X-Forwarded-For": f"198.51.100.{i + 1}"},
                client_host="10.1.2.3",
            )
            self.assertEqual(r.status_code, 401)
            self.assertEqual(r.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(r.headers.get("x-frame-options"), "DENY")
            self.assertEqual(r.headers.get("referrer-policy"), "no-referrer")

        blocked = self.client.request(
            "POST",
            "/api/v1/auth/login",
            json_body={"username": "nobody", "password": "wrong"},
            headers={"X-Forwarded-For": "203.0.113.99"},
            client_host="10.1.2.3",
        )
        self.assertEqual(blocked.status_code, 429)

    # 5. OFFLINE PACK KHÔNG CACHE PAYLOAD HỎNG KHI DB 2 LỖI
    def test_offline_pack_does_not_cache_degraded_quiz_db(self):
        class BrokenQuizSession:
            def query(self, *_args, **_kwargs):
                raise OperationalError("SELECT 1", {}, Exception("db2 down"))

            def rollback(self):
                pass

            def close(self):
                pass

        real_quiz_factory = deps.QuizSessionLocal
        deps.QuizSessionLocal = lambda: BrokenQuizSession()
        try:
            r_degraded = self.client.request("GET", "/api/v1/sync/offline-pack")
            self.assertEqual(r_degraded.status_code, 200)
            body1 = r_degraded.json()
            self.assertFalse(body1["quiz_sync_complete"])
            self.assertEqual(body1["total_cau_hoi_quiz"], 0)
            self.assertEqual(body1["total_cau_hoi"], 0)
        finally:
            deps.QuizSessionLocal = real_quiz_factory

        # Sau khi DB 2 hồi phục, request kế tiếp phải trả đủ câu hỏi (không bị dính cache 30 phút)
        r_ok = self.client.request("GET", "/api/v1/sync/offline-pack")
        self.assertEqual(r_ok.status_code, 200)
        body2 = r_ok.json()
        self.assertTrue(body2["quiz_sync_complete"])
        self.assertEqual(body2["total_cau_hoi_quiz"], 1)
        self.assertEqual(body2["total_cau_hoi"], 2)

    # 6. TIMELINE STREAM, INLINE LINKER, RANDOM QUIZ CYCLING & READINESS
    def test_timeline_inline_linker_random_quiz_and_health(self):
        # Health readiness
        ready = self.client.request("GET", "/health/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()["status"], "ready")

        # Zoom vào Era 2 (1954-1975) phải bắt đầu từ sự kiện đầu tiên của Era 2 (103), không kéo sự kiện 102 của Era 1 dù cùng năm 1954
        stream = self.client.request("GET", "/api/v1/timeline/stream?anchor_era_id=2&limit=5").json()
        self.assertEqual([ev["id"] for ev in stream["items"]], [103, 104])
        self.assertTrue(stream["has_more_up"])

        # Cuộn ngược lên quá khứ lấy đúng sự kiện 101, 100, 102 không lặp
        c = stream["prev_cursor"]
        stream_up = self.client.request(
            "GET",
            f"/api/v1/timeline/stream?direction=up&cursor_year={c['cursor_year']}&cursor_id={c['cursor_id']}&limit=5",
        ).json()
        self.assertEqual([ev["id"] for ev in stream_up["items"]], [101, 100, 102])

        # Event detail: khớp được "Chiến dịch Biên giới (1950)" trong nội dung nhưng KHÔNG tiêm <a> vào tiêu đề section Accordion
        detail = self.client.request("GET", "/api/v1/events/102").json()
        self.assertIn('<a href="event://100">Chiến dịch Biên giới (1950)</a>', detail["noi_dung_chi_tiet_linked"])
        titles = [s["title"] for s in detail["sections"]]
        self.assertIn("Chiến dịch Biên giới (1950) trong ký ức", titles)
        for t in titles:
            self.assertNotIn("<a ", t)

        # Kiểm tra tính đối xứng Tiền đề <-> Hệ quả (100 <-> 102) & lọc bỏ cạnh Navbox cách > 1000 năm (101)
        td_102 = detail["causal_flow"]["tien_de"]
        self.assertEqual([x["id"] for x in td_102], [100])
        self.assertTrue(td_102[0]["is_mutual"])

        detail_100 = self.client.request("GET", "/api/v1/events/100").json()
        hq_100 = detail_100["causal_flow"]["he_qua"]
        self.assertEqual([x["id"] for x in hq_100], [102])
        self.assertTrue(hq_100[0]["is_mutual"])

        # Fallback Lớp 2 không được kéo sự kiện cùng năm (102) hay khác thời kỳ làm Tiền đề cho 103 (Era 2, 1954)
        detail_103 = self.client.request("GET", "/api/v1/events/103").json()
        self.assertEqual(detail_103["causal_flow"]["tien_de"], [])
        self.assertEqual([x["id"] for x in detail_103["causal_flow"]["he_qua"]], [104])
        self.assertEqual(detail_103["causal_flow"]["he_qua"][0]["source"], "TIMELINE_CONTEXT")

        # include_raw_content=false bỏ 2 trường nội dung trùng lặp
        slim = self.client.request("GET", "/api/v1/events/102?include_raw_content=false").json()
        self.assertIsNone(slim["noi_dung_chi_tiet"])
        self.assertIsNone(slim["noi_dung_chi_tiet_linked"])
        self.assertTrue(len(slim["sections"]) >= 2)

        # Home feed chặn ngày lịch không hợp lệ (31/2 -> 400)
        self.assertEqual(self.client.request("GET", "/api/v1/home/feed?month=2&day=31").status_code, 400)

        # Random questions lọc theo era_id=1 và quay vòng đúng trong era_id=1 khi exclude hết
        rq = self.client.request("GET", "/api/v1/cau-hoi-on-tap/random?era_id=1&exclude_ids=11").json()
        self.assertEqual(rq["total_questions"], 1)
        self.assertEqual(rq["questions"][0]["id"], 11)

        # Kiểm tra các endpoint phụ trợ khác: year-detail giao thời, era context, search, random event, quiz event, all questions
        yd = self.client.request("GET", "/api/v1/timeline/year-detail/1954")
        self.assertEqual(yd.status_code, 200)
        self.assertEqual(len(yd.json()["eras_in_year"]), 2)

        era_ctx = self.client.request("GET", "/api/v1/eras/1/context")
        self.assertEqual(era_ctx.status_code, 200)
        self.assertEqual(era_ctx.json()["next_era"]["id"], 2)

        t_search = self.client.request("GET", "/api/v1/timeline/search?q=1954")
        self.assertEqual(t_search.status_code, 200)
        self.assertEqual(t_search.json()["total_eras"], 2)
        self.assertEqual(t_search.json()["total_events"], 2)

        e_search = self.client.request("GET", "/api/v1/events/search?q=Bạch%20Đằng")
        self.assertEqual(e_search.status_code, 200)
        self.assertEqual(e_search.json()[0]["id"], 101)

        self.assertEqual(self.client.request("GET", "/api/v1/events/random").status_code, 200)
        self.assertEqual(self.client.request("GET", "/api/v1/quiz/event/102").json()["total_questions"], 1)
        self.assertEqual(self.client.request("GET", "/api/v1/cau-hoi-on-tap/all").json()["total_questions"], 2)

        # Kiểm tra GZip middleware trả payload giải nén hợp lệ
        gz_resp = self.client.request("GET", "/api/v1/sync/offline-pack", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(gz_resp.status_code, 200)
        self.assertEqual(gz_resp.json()["total_events"], 5)

    # 7. DB 1 LỖI KHI LỌC ERA RANDOM QUIZ -> 503 + QUYỀN ADMIN XÓA BÌNH LUẬN + PRODUCTION SECRET GUARD
    def test_random_quiz_db1_error_admin_delete_and_prod_secret_guard(self):
        class BrokenCoreSession:
            def query(self, *_args, **_kwargs):
                raise OperationalError("SELECT 1", {}, Exception("db1 down"))

            def rollback(self):
                pass

            def close(self):
                pass

        real_core = deps.SessionLocal
        deps.SessionLocal = lambda: BrokenCoreSession()
        try:
            r_err = self.client.request("GET", "/api/v1/cau-hoi-on-tap/random?era_id=1")
            self.assertEqual(r_err.status_code, 503)
        finally:
            deps.SessionLocal = real_core

        # Admin có quyền xóa bình luận của user thường
        alice = self._register_user("member1", "member1@example.com")
        admin = self._register_user("boss1", "boss1@example.com")
        db = deps.SessionLocal()
        try:
            u = db.query(User).filter(User.username == "boss1").first()
            u.role = "ADMIN"
            db.commit()
        finally:
            db.close()

        c = self.client.request(
            "POST", "/api/v1/comments",
            headers={"Authorization": f"Bearer {alice['access_token']}"},
            json_body={"id_sukien": 102, "noi_dung": "Cần kiểm duyệt"},
        ).json()["comment"]

        del_resp = self.client.request(
            "DELETE", f"/api/v1/comments/{c['id']}",
            headers={"Authorization": f"Bearer {admin['access_token']}"},
        )
        self.assertEqual(del_resp.status_code, 200)

        # Kiểm tra guard fail-closed cho JWT_SECRET_KEY ở production
        orig_env = os.environ.get("APP_ENV")
        orig_secret = os.environ.get("JWT_SECRET_KEY")
        try:
            os.environ["APP_ENV"] = "production"
            os.environ["JWT_SECRET_KEY"] = "short"
            with self.assertRaises(RuntimeError):
                auth_utils._get_jwt_secret()
            os.environ.pop("JWT_SECRET_KEY", None)
            with self.assertRaises(RuntimeError):
                auth_utils._get_jwt_secret()
        finally:
            if orig_env is None:
                os.environ.pop("APP_ENV", None)
            else:
                os.environ["APP_ENV"] = orig_env
            if orig_secret is not None:
                os.environ["JWT_SECRET_KEY"] = orig_secret

    # 8. CỜ CHUYỂN TIẾP AUTH_ENFORCE_JWT=0 & CÁC NÂNG CẤP CORE API MỚI
    def test_transition_mode_auth_flag_and_core_api_enhancements(self):
        alice = self._register_user("legacy_alice", "legacy_alice@example.com")
        bob = self._register_user("legacy_bob", "legacy_bob@example.com")
        alice_id = alice["user_id"]
        bob_hdr = {"Authorization": f"Bearer {bob['access_token']}"}

        # Bật chế độ chuyển tiếp (AUTH_ENFORCE_JWT=0) cho app Android cũ chưa gắn Bearer
        os.environ["AUTH_ENFORCE_JWT"] = "0"

        # 1. Client cũ gọi bằng user_id không Bearer vẫn hoạt động bình thường
        self.assertEqual(self.client.request("GET", f"/api/v1/auth/session/{alice_id}").status_code, 200)
        self.assertEqual(
            self.client.request(
                "POST", "/api/v1/reading-progress",
                json_body={"id_user": alice_id, "id_sukien": 102, "toa_do_scroll": 500, "phan_tram_hoan_thanh": 100.0, "da_hoan_thanh": True},
            ).status_code,
            200,
        )
        bm = self.client.request("POST", "/api/v1/bookmarks/toggle", json_body={"id_user": alice_id, "id_sukien": 102})
        self.assertEqual(bm.status_code, 200)
        self.assertTrue(bm.json()["is_bookmarked"])
        self.assertTrue(bm.json()["bookmarked"])

        c_legacy = self.client.request(
            "POST", "/api/v1/comments",
            json_body={"id_user": alice_id, "id_sukien": 102, "noi_dung": "Bình luận từ client cũ"},
        )
        self.assertEqual(c_legacy.status_code, 201)

        # 2. Dù AUTH_ENFORCE_JWT=0: /auth/me vẫn bắt buộc Bearer, token rác -> 401, Bearer khác user -> 403
        self.assertEqual(self.client.request("GET", "/api/v1/auth/me").status_code, 401)
        self.assertEqual(
            self.client.request("GET", f"/api/v1/bookmarks/{alice_id}", headers={"Authorization": "Bearer bad.tok.en"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.request("GET", f"/api/v1/bookmarks/{alice_id}", headers=bob_hdr).status_code,
            403,
        )
        self.assertEqual(
            self.client.request("GET", f"/api/v1/home/feed?user_id={alice_id}", headers=bob_hdr).status_code,
            403,
        )

        # 3. Home feed đọc bookmarks_count từ DB 2 + Event detail có is_bookmarked (DB 2) và comment_count (DB 2)
        feed = self.client.request("GET", f"/api/v1/home/feed?user_id={alice_id}").json()
        self.assertEqual(feed["stats"]["bookmarks_count"], 1)

        ev_detail = self.client.request("GET", f"/api/v1/events/102?user_id={alice_id}").json()
        self.assertTrue(ev_detail["is_bookmarked"])
        self.assertEqual(ev_detail["comment_count"], 1)

        # 4. /timeline/search trả kèm backbone_events (3 mốc xương sống) trong matched_eras
        t_search = self.client.request("GET", "/api/v1/timeline/search?q=1954").json()
        self.assertGreaterEqual(len(t_search["matched_eras"]), 2)
        for era_item in t_search["matched_eras"]:
            self.assertIn("backbone_events", era_item)
            self.assertIn("opening", era_item["backbone_events"])

        # 5. /timeline/year-detail/{year} hỗ trợ lọc theme, user_id (is_completed) và trả loai_hinh từng sự kiện
        yd_battle = self.client.request("GET", f"/api/v1/timeline/year-detail/1954?theme=battle&user_id={alice_id}")
        self.assertEqual(yd_battle.status_code, 200)
        yd_data = yd_battle.json()
        self.assertEqual(yd_data["theme"], "battle")
        self.assertEqual(yd_data["total_events"], 1)
        ev_in_yd = yd_data["months"][0]["events"][0]
        self.assertEqual(ev_in_yd["id"], 102)
        self.assertEqual(ev_in_yd["loai_hinh"], "CHIEN_TRANH")
        self.assertTrue(ev_in_yd["is_completed"])

        # 6. /events/search hỗ trợ alias category=battle và báo 400 nếu mâu thuẫn với theme
        cat_search = self.client.request("GET", "/api/v1/events/search?category=battle")
        self.assertEqual(cat_search.status_code, 200)
        self.assertTrue(any(ev["id"] == 102 for ev in cat_search.json()))
        self.assertEqual(
            self.client.request("GET", "/api/v1/events/search?theme=battle&category=culture").status_code,
            400,
        )

        # 7. /sync/offline-pack tự lọc bỏ cạnh Navbox (>1000 năm), chuẩn hóa chiều và đồng bộ 2 chiều cho Room DB
        db = deps.SessionLocal()
        try:
            lk = db.query(LienKetSuKien).filter_by(id_sukien_goc=102, id_sukien_lien_quan=104).first()
            lk.loai_lien_ket = "TIEN_DE"  # Cố tình đảo sai chiều trong DB 1 (1954 -> 1975 phải là KET_QUA)
            db.commit()
        finally:
            db.close()

        main_module.clear_offline_pack_cache()
        pack = self.client.request("GET", "/api/v1/sync/offline-pack").json()
        links_map = {(lk["id_sukien_goc"], lk["id_sukien_lien_quan"]): lk["loai_lien_ket"] for lk in pack["links"]}
        self.assertEqual(links_map.get((102, 104)), "KET_QUA")
        self.assertEqual(links_map.get((104, 102)), "TIEN_DE")  # Tự đồng bộ cạnh đảo chiều cho Room DB
        self.assertNotIn((102, 101), links_map)  # Cạnh nhiễu cách 1016 năm bị loại bỏ

    # 9. THUMBNAIL FALLBACK (IMAGE is_thumbnail=False) & TRƯỜNG thumbnail_url TRÊN EVENT DETAIL
    def test_thumbnail_fallback_and_detail_thumbnail_url(self):
        db = deps.SessionLocal()
        try:
            db.add_all([
                # Sự kiện 100: có video (kể cả lỡ gắn is_thumbnail=True) + ảnh IMAGE is_thumbnail=False -> phải lấy ảnh IMAGE
                Media(
                    id_sukien=100,
                    loai_media="YOUTUBE_VIDEO",
                    url_link="https://www.youtube.com/watch?v=video100",
                    tieu_de="Video 100",
                    is_thumbnail=True,
                ),
                Media(
                    id_sukien=100,
                    loai_media="IMAGE",
                    url_link="https://cdn.example.com/bg1950_fallback.jpg",
                    tieu_de="Ảnh Biên giới 1950",
                    is_thumbnail=False,
                ),
                # Sự kiện 101: chỉ có video YouTube -> thumbnail_url phải là None
                Media(
                    id_sukien=101,
                    loai_media="YOUTUBE_VIDEO",
                    url_link="https://www.youtube.com/watch?v=video101",
                    tieu_de="Video 101",
                    is_thumbnail=True,
                ),
            ])
            db.commit()
        finally:
            db.close()

        # 1. Event detail trả top-level thumbnail_url đúng cho cả 3 trường hợp
        d102 = self.client.request("GET", "/api/v1/events/102").json()
        self.assertEqual(d102["thumbnail_url"], "https://cdn.example.com/dbp_thumb.jpg")

        d100 = self.client.request("GET", "/api/v1/events/100").json()
        self.assertEqual(d100["thumbnail_url"], "https://cdn.example.com/bg1950_fallback.jpg")

        d101 = self.client.request("GET", "/api/v1/events/101").json()
        self.assertIsNone(d101["thumbnail_url"])

        # 2. get_thumbnail_subquery trên timeline/stream & events/search không rơi ảnh is_thumbnail=False và không lấy video
        stream = self.client.request("GET", "/api/v1/timeline/stream?direction=down&limit=20").json()
        thumbs_by_id = {item["id"]: item.get("thumbnail_url") for item in stream["items"]}

        self.assertEqual(thumbs_by_id.get(102), "https://cdn.example.com/dbp_thumb.jpg")
        self.assertEqual(thumbs_by_id.get(100), "https://cdn.example.com/bg1950_fallback.jpg")
        self.assertIsNone(thumbs_by_id.get(101))

        search_res = self.client.request("GET", "/api/v1/events/search?q=Biên giới").json()
        ev100_search = next(ev for ev in search_res if ev["id"] == 100)
        self.assertEqual(ev100_search["thumbnail_url"], "https://cdn.example.com/bg1950_fallback.jpg")


if __name__ == "__main__":
    unittest.main()
