# LichSuVietNam_App (Backend API & ETL)

Hệ thống Backend FastAPI và pipeline ETL (Wikipedia, YouTube, Cloudinary) cho ứng dụng di động **Lịch Sử Việt Nam Tương Tác**.

## Cấu trúc thư mục

- `be/main.py`: Khởi tạo FastAPI, middleware (CORS, GZip, Security Headers), Healthcheck (`/`, `/health/ready`), Timeline, Events và Offline Sync Pack.
- `be/deps.py`: Quản lý DB sessions (`get_db`, `get_quiz_db`), rate limiter theo IP, cache dùng chung và query helper.
- `be/auth_utils.py`: Băm mật khẩu (`bcrypt`), tạo/xác thực/thu hồi JWT (`HS256`) và FastAPI auth dependencies.
- `be/database_config.py`: Định nghĩa mô hình ORM cho 2 database (`CORE_TABLES` và `TUNG_TABLES`) kèm hàm `ensure_indexes()`.
- `be/routers/auth.py`: Đăng ký, đăng nhập, làm mới phiên (`/auth/refresh`), đăng xuất (`/auth/logout`), kiểm tra phiên (`/auth/me`) và tiến trình đọc.
- `be/routers/bookmarks.py`: API quản lý `danh_sach_yeu_thich` (trên DB 2 của Tùng).
- `be/routers/home_context.py`: Home Feed tổng hợp, Hồ sơ Thời đại và tìm kiếm đa tầng (kèm `backbone_events`).
- `be/routers/quiz_comments.py`: Quiz theo sự kiện (kèm `user_status`), ngân hàng câu hỏi ôn tập (lọc `era_id`/`event_id`/`exclude_ids`), kết quả Quiz phân trang và Diễn đàn bình luận.
- `be/etl/`: Script seed giai đoạn, seed người dùng, seed ngân hàng Quiz (`seed_quiz.py`), cào Wikipedia (`crawl_wiki.py`), lọc video YouTube (`crawl_youtube.py`) và kiểm tra/dọn dữ liệu DB 1 (`audit_clean_events.py`).
- `be/tests/`: Bộ kiểm thử tự động (`unittest` + SQLite in-memory).

## Biến môi trường (`be/.env`)

- `DATABASE_URL`: Chuỗi kết nối PostgreSQL chính (Users, Sự kiện, Giai đoạn, Media, Tiến trình đọc).
- `QUIZ_DATABASE_URL`: Chuỗi kết nối PostgreSQL cho Quiz, Diễn đàn và Bookmarks (mặc định dùng chung `DATABASE_URL` nếu bỏ trống).
- `JWT_SECRET_KEY`: Khóa bí mật ký phiên JWT (tối thiểu 32 ký tự ở production; nếu để trống ở local dev, server sinh khóa tạm trong RAM).
- `AUTH_ENFORCE_JWT`: Cờ chuyển tiếp bảo mật JWT (`0` = mặc định cho phép client Android cũ chưa gắn Bearer token tiếp tục chạy song song khi đang tích hợp; `1` = bắt buộc `Authorization: Bearer` 100% và khóa IDOR hoàn toàn).
- `JWT_ACCESS_EXPIRE_MINUTES`: Thời hạn access token theo phút (mặc định `1440` = 24 giờ).
- `JWT_REFRESH_EXPIRE_DAYS`: Thời hạn refresh token theo ngày (mặc định `30` ngày).
- `APP_ENV`: Đặt `production` để bắt buộc `JWT_SECRET_KEY` hợp lệ khi khởi chạy.
- `CORS_ALLOW_ORIGINS`: Danh sách origin cho phép, phân tách dấu phẩy (mặc định `*`).
- `TRUST_PROXY_HEADERS`: Đặt `1` chỉ khi chạy sau reverse proxy đáng tin cậy để đọc `X-Forwarded-For`.
- `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `YOUTUBE_API_KEY`: Dùng cho pipeline ETL.

## Xác thực phiên (JWT Bearer) cho Mobile App

1. Gọi `POST /api/v1/auth/register` hoặc `POST /api/v1/auth/login` để nhận `access_token`, `refresh_token`, `token_type: "bearer"`, `expires_in`.
2. Gắn header `Authorization: Bearer <access_token>` cho các endpoint cần xác thực:
   - Phiên: `GET /api/v1/auth/me`, `GET /api/v1/auth/session/{user_id}`, `POST /api/v1/auth/logout`
   - Cá nhân hóa & ghi dữ liệu: `POST/GET /api/v1/reading-progress...`, `POST/GET /api/v1/bookmarks...`, `POST/GET /api/v1/quiz/results...`, `POST/PUT/DELETE /api/v1/comments...`
   - Cá nhân hóa trên API công khai (`GET /api/v1/home/feed`, `/timeline/overview`, `/timeline/stream`, `/events/{id}`): gửi kèm Bearer token (không gửi token sẽ trả chế độ khách).
3. Khi `access_token` hết hạn, gọi `POST /api/v1/auth/refresh` với `{"refresh_token": "..."}` để nhận cặp token mới.

## Cài đặt & Chạy local

```bash
cd be
pip install -r requirements.txt        # Chỉ chạy API
# hoặc pip install -r requirements-etl.txt  # Nếu chạy thêm script ETL

python database_config.py              # Tạo bảng & bổ sung index còn thiếu
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Chạy bằng Docker Compose:

```bash
docker compose up -d --build           # Chạy Backend nối Supabase theo be/.env
docker compose --profile local-db up -d  # Kèm Postgres + pgAdmin local
```

## Dọn dữ liệu DB 1 & Chạy kiểm thử tự động

```bash
cd be
python etl/audit_clean_events.py --dry-run   # Rà soát năm sai, bài thời sự lạc tông và chiều liên kết (không ghi DB)
python etl/audit_clean_events.py --apply     # Áp dụng sửa/xóa kèm sao lưu JSON vào be/etl/backups/
python -m unittest discover -s tests -v
```
