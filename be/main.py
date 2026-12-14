import logging
import os
import re
import threading
import time
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, text, tuple_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import deps
from auth_utils import get_optional_current_user, resolve_optional_user_id
from database_config import (
    Base,
    BinhLuan,
    CauHoiOnTap,
    CauHoiQuiz,
    DanhSachYeuThich,
    GiaiDoanLichSu,
    LienKetSuKien,
    Media,
    SuKien,
    TienTrinhDoc,
    User,
    quiz_engine,
)
from deps import (
    PG_INT_MAX,
    PG_INT_MIN,
    apply_theme_filter,
    base_event_card_query,
    check_rate_limit,
    get_cached_overview_base,
    get_db,
    get_era_flow_for_era_id,
    get_quiz_db,
    get_thumbnail_subquery,
    is_valid_causal_link,
    normalize_theme,
    serialize_event_card,
    serialize_question,
)
from routers.auth import router as auth_router
from routers.bookmarks import router as bookmarks_router
from routers.home_context import (
    router as home_context_router,
    search_events_rows,
)
from routers.quiz_comments import router as quiz_comments_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Đảm bảo bảng danh_sach_yeu_thich được tạo tự động trên DB 2 khi khởi chạy server thực tế
    if os.getenv("SKIP_AUTO_CREATE_TABLES") != "1" and not _app.dependency_overrides:
        try:
            Base.metadata.create_all(
                bind=quiz_engine,
                tables=[DanhSachYeuThich.__table__],
                checkfirst=True,
            )
        except SQLAlchemyError:
            logger.exception("Không thể kiểm tra/khởi tạo bảng danh_sach_yeu_thich trên DB 2 khi startup")
    yield


# Khởi tạo ứng dụng FastAPI
app = FastAPI(
    title="Lịch Sử VN - Backend API",
    version="2.4",
    description="Hệ thống API hỗ trợ Timeline Pinch-to-Zoom 3 tầng, Dòng chảy Nhân - Quả 2 tầng, Offline-First Sync, Home Feed, Bookmarks, JWT Auth & Quiz/Diễn đàn",
    lifespan=lifespan,
)

# Cấu hình CORS (mặc định "*" cho Mobile App dev; đặt CORS_ALLOW_ORIGINS=https://... cho production)
_raw_origins = os.getenv("CORS_ALLOW_ORIGINS", "*").strip()
_allow_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()] or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allow_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Bật nén GZip cho toàn bộ API (đặc biệt hiệu quả cho gói Offline-Pack)
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


# Bộ nhớ đệm gói Offline-Pack (có Lock chống stampede và không cache payload bị lỗi DB 2)
_OFFLINE_PACK_CACHE = {"data": None, "expires_at": 0.0}
_OFFLINE_PARTIAL_CACHE: dict[int, dict] = {}
_OFFLINE_PARTIAL_MAX_ENTRIES = 16
_OFFLINE_PACK_LOCK = threading.Lock()


def clear_offline_pack_cache() -> None:
    with _OFFLINE_PACK_LOCK:
        _OFFLINE_PACK_CACHE["data"] = None
        _OFFLINE_PACK_CACHE["expires_at"] = 0.0
        _OFFLINE_PARTIAL_CACHE.clear()


_SECTION_HEADING_RE = re.compile(r"(?m)^\s*={2,6}\s*(.+?)\s*={2,6}\s*$")
_INLINE_IMAGE_RE = re.compile(r"\[\[IMAGE:([^\]|]+?)(?:\|([^\]]*))?\]\]")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


# Hàm tự động tìm kiếm các sự kiện có liên quan xuất hiện trong nội dung của bài viết
def inject_inline_event_links(content: str, related_events_list: list) -> str:
    if not content or not related_events_list:
        return content

    # Tạo danh sách các mẫu cần tìm: (chuỗi_cần_tìm, id_sự_kiện_đích)
    patterns_to_link = []
    for rel in related_events_list:
        ev_id = rel["id"]
        ev_title = rel["ten_sukien"].strip()
        ev_year = rel["nam_dien_ra"]

        # 1. Ưu tiên khớp chính xác tên sự kiện trước
        if len(ev_title) > 3:
            clean_title = re.sub(r"\s*\(\d+\)", "", ev_title).strip()
            patterns_to_link.append((re.escape(ev_title), ev_id))
            if clean_title != ev_title and len(clean_title) > 4:
                patterns_to_link.append((re.escape(clean_title), ev_id))

        # 2. Khớp cụm từ "năm XXXX" (hỗ trợ cả năm âm TCN / TrCN)
        if ev_year:
            if ev_year < 0:
                patterns_to_link.append((rf"năm\s+{abs(ev_year)}\s*(?:TCN|TrCN)", ev_id))
            else:
                patterns_to_link.append((rf"năm\s+{ev_year}", ev_id))

    # Sắp xếp ưu tiên chuỗi dài trước để tránh cắt nhầm chuỗi con
    patterns_to_link.sort(key=lambda x: len(x[0]), reverse=True)

    # Tạm ẩn thẻ ảnh [[IMAGE:...]] và dòng tiêu đề == ... == để không làm hỏng URL/caption/Accordion title
    masked_tokens: list[str] = []

    def _mask_token(match):
        idx = len(masked_tokens)
        masked_tokens.append(match.group(0))
        return f"\x00MASK_{idx}\x00"

    modified_content = re.sub(r"\[\[IMAGE:[^\]]*\]\]", _mask_token, content)
    modified_content = _SECTION_HEADING_RE.sub(_mask_token, modified_content)

    linked_ids_done = set()
    for pattern_str, target_id in patterns_to_link:
        # Mỗi sự kiện liên quan chỉ cần highlight lần xuất hiện đầu tiên để bài đọc không bị rối mắt
        if target_id in linked_ids_done:
            continue

        # Dùng (?<!\w)...(?!\w) thay cho \b để khớp cả tên kết thúc bằng dấu ")" như "Trận Bạch Đằng (938)"
        regex = re.compile(
            rf"(?<!>)(?<!\w)({pattern_str})(?!\w)(?![^<]*</a>)",
            flags=re.IGNORECASE,
        )
        if regex.search(modified_content):
            modified_content = regex.sub(
                rf'<a href="event://{target_id}">\1</a>',
                modified_content,
                count=1,
            )
            linked_ids_done.add(target_id)

    for idx, original in enumerate(masked_tokens):
        modified_content = modified_content.replace(f"\x00MASK_{idx}\x00", original)

    return modified_content


def _count_plain_words(text: Optional[str]) -> int:
    if not text:
        return 0
    plain = _INLINE_IMAGE_RE.sub(" ", text)
    plain = _HTML_TAG_RE.sub(" ", plain)
    return len(re.findall(r"\S+", plain))


def estimate_reading_time_minutes(text: Optional[str]) -> int:
    words = _count_plain_words(text)
    if words == 0:
        return 1
    return max(1, round(words / 200))


def parse_article_sections(content: Optional[str]) -> list:
    if not content or not content.strip():
        return []

    parts = _SECTION_HEADING_RE.split(content)
    raw_sections = []
    intro = parts[0].strip()
    if intro:
        raw_sections.append(("Tổng quan", intro))

    for i in range(1, len(parts), 2):
        title = parts[i].strip()
        body = parts[i + 1].strip() if i + 1 < len(parts) else ""
        if body:
            raw_sections.append((title or "Chi tiết", body))

    sections = []
    for title, raw_body in raw_sections:
        images = [
            {
                "url": m.group(1).strip(),
                "caption": (m.group(2) or "").strip(),
            }
            for m in _INLINE_IMAGE_RE.finditer(raw_body)
        ]
        cleaned_body = _INLINE_IMAGE_RE.sub("", raw_body)
        cleaned_body = re.sub(r"\n{3,}", "\n\n", cleaned_body).strip()
        if not cleaned_body and not images:
            continue
        sections.append(
            {
                "index": len(sections),
                "title": title,
                "content": cleaned_body,
                "images": images,
                "word_count": _count_plain_words(cleaned_body),
            }
        )

    return sections


# 1. HEALTH CHECKS
@app.get("/", tags=["Health Check"])
def root_health_check():
    return {
        "status": "online",
        "service": "Lịch Sử Việt Nam Tương Tác - Backend API",
        "version": "2.4",
        "docs_url": "/docs",
    }


@app.get("/health/ready", tags=["Health Check"])
def readiness_check():
    core_ok = False
    quiz_ok = False

    core_db = deps.SessionLocal()
    try:
        core_db.execute(text("SELECT 1"))
        core_ok = True
    except SQLAlchemyError:
        logger.warning("Readiness check thất bại trên Core DB", exc_info=True)
    finally:
        core_db.close()

    q_db = deps.QuizSessionLocal()
    try:
        q_db.execute(text("SELECT 1"))
        quiz_ok = True
    except SQLAlchemyError:
        logger.warning("Readiness check thất bại trên Quiz DB", exc_info=True)
    finally:
        q_db.close()

    status_code = 200 if core_ok else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if (core_ok and quiz_ok) else ("degraded" if core_ok else "unavailable"),
            "databases": {
                "core": "ok" if core_ok else "error",
                "quiz": "ok" if quiz_ok else "error",
            },
        },
    )


# 2. CỤM API TIMELINE ĐA TẦNG (PINCH-TO-ZOOM & STREAM)
@app.get("/api/v1/timeline/overview", tags=["Timeline (Pinch-to-Zoom)"])
def get_timeline_overview(
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp Bearer token nếu truyền"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    effective_user_id = resolve_optional_user_id(current_user, user_id)
    base_list = get_cached_overview_base(db)
    if effective_user_id is None:
        return base_list

    completed_by_era = dict(
        db.query(SuKien.id_giai_doan, func.count(TienTrinhDoc.id))
        .join(SuKien, TienTrinhDoc.id_sukien == SuKien.id)
        .filter(TienTrinhDoc.id_user == effective_user_id, TienTrinhDoc.da_hoan_thanh == True)
        .group_by(SuKien.id_giai_doan)
        .all()
    )
    enriched = []
    for item in base_list:
        total = item["so_su_kien"]
        done = completed_by_era.get(item["id"], 0)
        copy_item = dict(item)
        copy_item["completed_events_count"] = done
        copy_item["progress_percent"] = round((done / total) * 100, 1) if total > 0 else 0.0
        enriched.append(copy_item)
    return enriched


@app.get("/api/v1/timeline/stream", tags=["Timeline (Pinch-to-Zoom)"])
def stream_timeline_events(
    limit: int = Query(20, ge=5, le=100, description="Số sự kiện tải mỗi lượt (mặc định 20)"),
    anchor_era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="ID giai đoạn khi người dùng đặt 2 ngón tay zoom"),
    anchor_year: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Năm cụ thể khi nhảy điểm neo"),
    cursor_year: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Năm của sự kiện ở mép màn hình dùng làm con trỏ"),
    cursor_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="ID của sự kiện ở mép màn hình dùng làm con trỏ"),
    direction: str = Query("down", pattern="^(down|up)$", description="'down': cuộn xuống tương lai | 'up': vuốt ngược về quá khứ"),
    theme: Optional[str] = Query(None, description="Lọc theo chủ đề lịch sử: all, battle, uprising, dynasty, culture"),
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp Bearer token nếu truyền"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    effective_user_id = resolve_optional_user_id(current_user, user_id)

    if (cursor_year is None) != (cursor_id is None):
        raise HTTPException(
            status_code=400,
            detail="Cần truyền đồng thời cả cursor_year và cursor_id",
        )

    normalized_theme = normalize_theme(theme)
    base_query = base_event_card_query(db)
    if normalized_theme:
        base_query = apply_theme_filter(base_query, normalized_theme)

    # Khóa sắp xếp 4 cột đồng bộ tuyệt đối giữa ORDER BY và cursor WHERE (NULL xếp cuối khi ASC)
    month_sort = func.coalesce(SuKien.thang_dien_ra, 99)
    day_sort = func.coalesce(SuKien.ngay_dien_ra, 99)
    event_sort_key = tuple_(SuKien.nam_dien_ra, month_sort, day_sort, SuKien.id)

    def _to_sort_tuple(nam: int, thang: Optional[int], ngay: Optional[int], ev_id: int):
        return (nam, thang if thang is not None else 99, ngay if ngay is not None else 99, ev_id)

    # KỊCH BẢN 1: Bắt đầu Zoom từ 1 Giai đoạn hoặc mốc năm
    if cursor_year is None and cursor_id is None:
        start_year = anchor_year
        start_tuple = None
        anchor_era_info = None

        if anchor_era_id is not None:
            era_obj = db.query(GiaiDoanLichSu).filter(GiaiDoanLichSu.id == anchor_era_id).first()
            if not era_obj:
                raise HTTPException(status_code=404, detail="Không tìm thấy giai đoạn lịch sử này")

            anchor_era_info = {
                "id": era_obj.id,
                "ten_giai_doan": era_obj.ten_giai_doan,
                "nam_bat_dau": era_obj.nam_bat_dau,
                "nam_ket_thuc": era_obj.nam_ket_thuc,
                "loai_hinh": era_obj.loai_hinh,
            }
            if start_year is None:
                # Ghim đúng sự kiện đầu tiên của giai đoạn được chọn (kể cả khi năm đầu trùng thời kỳ trước)
                first_ev_q = (
                    db.query(SuKien.nam_dien_ra, SuKien.thang_dien_ra, SuKien.ngay_dien_ra, SuKien.id)
                    .filter(SuKien.id_giai_doan == anchor_era_id)
                )
                if normalized_theme:
                    first_ev_q = apply_theme_filter(first_ev_q, normalized_theme)
                first_ev_in_era = (
                    first_ev_q.order_by(SuKien.nam_dien_ra.asc(), month_sort.asc(), day_sort.asc(), SuKien.id.asc())
                    .first()
                )
                if first_ev_in_era:
                    start_tuple = _to_sort_tuple(
                        first_ev_in_era.nam_dien_ra,
                        first_ev_in_era.thang_dien_ra,
                        first_ev_in_era.ngay_dien_ra,
                        first_ev_in_era.id,
                    )
                else:
                    start_year = era_obj.nam_bat_dau

        if start_tuple is not None:
            query = base_query.filter(event_sort_key >= start_tuple)
        elif start_year is not None:
            query = base_query.filter(SuKien.nam_dien_ra >= start_year)
        else:
            query = base_query

        events = (
            query.order_by(SuKien.nam_dien_ra.asc(), month_sort.asc(), day_sort.asc(), SuKien.id.asc())
            .limit(limit)
            .all()
        )
    else:
        anchor_era_info = None
        cursor_row = (
            db.query(SuKien.nam_dien_ra, SuKien.thang_dien_ra, SuKien.ngay_dien_ra)
            .filter(SuKien.id == cursor_id)
            .first()
        )
        if cursor_row:
            cursor_tuple = _to_sort_tuple(
                cursor_row.nam_dien_ra,
                cursor_row.thang_dien_ra,
                cursor_row.ngay_dien_ra,
                cursor_id,
            )
        else:
            fallback = 99 if direction == "down" else 0
            cursor_tuple = (cursor_year, fallback, fallback, cursor_id)

        if direction == "down":
            events = (
                base_query.filter(event_sort_key > cursor_tuple)
                .order_by(SuKien.nam_dien_ra.asc(), month_sort.asc(), day_sort.asc(), SuKien.id.asc())
                .limit(limit)
                .all()
            )
        else:
            events = (
                base_query.filter(event_sort_key < cursor_tuple)
                .order_by(SuKien.nam_dien_ra.desc(), month_sort.desc(), day_sort.desc(), SuKien.id.desc())
                .limit(limit)
                .all()
            )
            events = list(reversed(events))

    has_more_up = False
    has_more_down = False
    prev_cursor = None
    next_cursor = None

    if events:
        first_ev = events[0]
        last_ev = events[-1]
        prev_cursor = {"cursor_year": first_ev.nam_dien_ra, "cursor_id": first_ev.id}
        next_cursor = {"cursor_year": last_ev.nam_dien_ra, "cursor_id": last_ev.id}

        first_tuple = _to_sort_tuple(first_ev.nam_dien_ra, first_ev.thang_dien_ra, first_ev.ngay_dien_ra, first_ev.id)
        last_tuple = _to_sort_tuple(last_ev.nam_dien_ra, last_ev.thang_dien_ra, last_ev.ngay_dien_ra, last_ev.id)

        up_q = db.query(SuKien.id).filter(event_sort_key < first_tuple)
        down_q = db.query(SuKien.id).filter(event_sort_key > last_tuple)
        if normalized_theme:
            up_q = apply_theme_filter(up_q, normalized_theme)
            down_q = apply_theme_filter(down_q, normalized_theme)

        has_more_up = up_q.first() is not None
        has_more_down = down_q.first() is not None

    completed_ids = set()
    if effective_user_id is not None and events:
        returned_ids = [e.id for e in events]
        completed_rows = (
            db.query(TienTrinhDoc.id_sukien)
            .filter(
                TienTrinhDoc.id_user == effective_user_id,
                TienTrinhDoc.id_sukien.in_(returned_ids),
                TienTrinhDoc.da_hoan_thanh == True,
            )
            .all()
        )
        completed_ids = {r.id_sukien for r in completed_rows}

    year_groups_dict = defaultdict(list)
    flat_items = []

    for e in events:
        item_data = serialize_event_card(e)
        item_data["is_completed"] = e.id in completed_ids
        flat_items.append(item_data)
        year_groups_dict[e.nam_dien_ra].append(item_data)

    year_blocks = [
        {
            "nam": y,
            "id_giai_doan": ev_list[0]["id_giai_doan"],
            "ten_giai_doan": ev_list[0]["ten_giai_doan"],
            "loai_hinh": ev_list[0]["loai_hinh"],
            "has_month_detail": any(ev["thang_dien_ra"] is not None for ev in ev_list),
            "so_su_kien": len(ev_list),
            "events": ev_list,
        }
        for y, ev_list in year_groups_dict.items()
    ]

    return {
        "anchor_era": anchor_era_info,
        "direction": direction,
        "theme": normalized_theme or "all",
        "count": len(flat_items),
        "has_more_up": has_more_up,
        "has_more_down": has_more_down,
        "prev_cursor": prev_cursor,
        "next_cursor": next_cursor,
        "year_blocks": year_blocks,
        "items": flat_items,
    }


@app.get("/api/v1/timeline/year-detail/{year}", tags=["Timeline (Pinch-to-Zoom)"])
def get_year_month_breakdown(
    year: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    theme: Optional[str] = Query(None, description="Lọc theo chủ đề lịch sử: all, battle, uprising, dynasty, culture"),
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: ID người dùng để gắn cờ is_completed"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    effective_user_id = resolve_optional_user_id(current_user, user_id)
    normalized_theme = normalize_theme(theme)

    q = base_event_card_query(db).filter(SuKien.nam_dien_ra == year)
    if normalized_theme:
        q = apply_theme_filter(q, normalized_theme)

    events = (
        q.order_by(
            SuKien.thang_dien_ra.asc().nulls_last(),
            SuKien.ngay_dien_ra.asc().nulls_last(),
            SuKien.id.asc(),
        )
        .all()
    )

    if not events:
        raise HTTPException(status_code=404, detail=f"Không có sự kiện nào trong năm {year}")

    completed_ids = set()
    if effective_user_id is not None:
        returned_ids = [e.id for e in events]
        completed_rows = (
            db.query(TienTrinhDoc.id_sukien)
            .filter(
                TienTrinhDoc.id_user == effective_user_id,
                TienTrinhDoc.id_sukien.in_(returned_ids),
                TienTrinhDoc.da_hoan_thanh == True,
            )
            .all()
        )
        completed_ids = {r.id_sukien for r in completed_rows}

    has_month_data = any(e.thang_dien_ra is not None for e in events)
    months_dict = defaultdict(list)
    eras_seen: dict[int, dict] = {}

    for e in events:
        if e.id_giai_doan is not None and e.id_giai_doan not in eras_seen:
            eras_seen[e.id_giai_doan] = {
                "id": e.id_giai_doan,
                "ten_giai_doan": e.ten_giai_doan,
                "loai_hinh": e.loai_hinh,
            }
        m_key = e.thang_dien_ra if e.thang_dien_ra is not None else 0
        months_dict[m_key].append(
            {
                "id": e.id,
                "id_giai_doan": e.id_giai_doan,
                "ten_giai_doan": e.ten_giai_doan,
                "loai_hinh": e.loai_hinh,
                "ten_sukien": e.ten_sukien,
                "nam_dien_ra": e.nam_dien_ra,
                "thang_dien_ra": e.thang_dien_ra,
                "ngay_dien_ra": e.ngay_dien_ra,
                "noi_dung_tom_tat": e.noi_dung_tom_tat,
                "thumbnail_url": e.thumbnail_url,
                "is_completed": e.id in completed_ids,
            }
        )

    sorted_month_keys = sorted(months_dict.keys(), key=lambda x: (x == 0, x))

    return {
        "year": year,
        "theme": normalized_theme or "all",
        "id_giai_doan": events[0].id_giai_doan,
        "ten_giai_doan": events[0].ten_giai_doan,
        "loai_hinh": events[0].loai_hinh,
        "eras_in_year": list(eras_seen.values()),
        "can_zoom_to_months": has_month_data,
        "zoom_state": "MONTH_BREAKDOWN" if has_month_data else "LOCKED_AT_YEAR",
        "total_events": len(events),
        "months": [
            {
                "thang": m if m != 0 else None,
                "label": f"Tháng {m}" if m != 0 else f"Diễn ra trong năm {year} (Chưa rõ tháng)",
                "events": months_dict[m],
            }
            for m in sorted_month_keys
        ],
    }


# 3. CHI TIẾT SỰ KIỆN, MEDIA, NHÂN QUẢ & TÌM KIẾM
@app.get("/api/v1/events/search", tags=["Events"])
def search_events(
    q: Optional[str] = Query(None, max_length=100, description="Từ khóa tên sự kiện, tóm tắt hoặc số năm"),
    era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc theo ID giai đoạn lịch sử"),
    from_year: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc từ năm (VD: -257 hoặc 938)"),
    to_year: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc đến năm (VD: 1975)"),
    theme: Optional[str] = Query(None, description="Lọc chủ đề: all, battle, uprising, dynasty, culture"),
    category: Optional[str] = Query(None, description="Alias tương thích của theme (VD: category=battle)"),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    norm_theme = normalize_theme(theme)
    norm_category = normalize_theme(category)
    if norm_theme and norm_category and norm_theme != norm_category:
        raise HTTPException(status_code=400, detail="Tham số theme và category không được mâu thuẫn nhau")
    normalized_theme = norm_theme or norm_category
    clean_q = q.strip() if q else ""
    return search_events_rows(
        db=db,
        clean_q=clean_q,
        era_id=era_id,
        from_year=from_year,
        to_year=to_year,
        normalized_theme=normalized_theme,
        limit=limit,
    )


@app.get("/api/v1/events/random", tags=["Events"])
def get_random_event(
    theme: Optional[str] = Query(None, description="Tùy chọn lọc chủ đề: all, battle, uprising, dynasty, culture"),
    exclude_event_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Bỏ qua sự kiện vừa xem"),
    db: Session = Depends(get_db),
):
    normalized_theme = normalize_theme(theme)
    thumb_sub = get_thumbnail_subquery(db)
    base_q = base_event_card_query(db, thumb_sub=thumb_sub)
    if normalized_theme:
        base_q = apply_theme_filter(base_q, normalized_theme)
    if exclude_event_id is not None:
        base_q = base_q.filter(SuKien.id != exclude_event_id)

    row = (
        base_q.filter(thumb_sub.c.thumbnail_url.isnot(None), SuKien.nam_dien_ra <= 2020)
        .order_by(func.random())
        .first()
    )
    if not row:
        row = base_q.order_by(func.random()).first()
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy sự kiện lịch sử phù hợp")

    return serialize_event_card(row)


@app.get("/api/v1/events/{event_id}", tags=["Events"])
def get_event_detail(
    event_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp Bearer token nếu truyền"),
    include_raw_content: bool = Query(True, description="Đặt false để bỏ 2 trường văn bản lặp khi client đã dùng sections"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    effective_user_id = resolve_optional_user_id(current_user, user_id)

    event = db.query(SuKien).filter(SuKien.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="Không tìm thấy sự kiện")

    # Lấy thông tin thời kỳ + era_flow trực tiếp từ cache dùng chung (giảm 2 truy vấn)
    era_flow = get_era_flow_for_era_id(db, event.id_giai_doan)
    era = era_flow["current_era"]

    medias = (
        db.query(Media)
        .filter(Media.id_sukien == event_id, Media.loai_media != "NO_VIDEO")
        .all()
    )

    thumb_sub = get_thumbnail_subquery(db)

    forward_links = (
        db.query(
            LienKetSuKien.loai_lien_ket,
            SuKien.id,
            SuKien.id_giai_doan,
            SuKien.ten_sukien,
            SuKien.nam_dien_ra,
            thumb_sub.c.thumbnail_url,
        )
        .join(SuKien, LienKetSuKien.id_sukien_lien_quan == SuKien.id)
        .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
        .filter(LienKetSuKien.id_sukien_goc == event_id)
        .all()
    )

    backward_links = (
        db.query(
            LienKetSuKien.loai_lien_ket,
            SuKien.id,
            SuKien.id_giai_doan,
            SuKien.ten_sukien,
            SuKien.nam_dien_ra,
            thumb_sub.c.thumbnail_url,
        )
        .join(SuKien, LienKetSuKien.id_sukien_goc == SuKien.id)
        .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
        .filter(LienKetSuKien.id_sukien_lien_quan == event_id)
        .all()
    )

    # Phân loại tất định theo mốc năm, lọc bỏ cạnh nhiễu Navbox và ưu tiên đối xứng liên kết 2 chiều A <-> B
    out_ids = {r.id for r in forward_links}
    in_ids = {r.id for r in backward_links}
    related_grouped = defaultdict(list)
    flat_related = []
    seen_rel_ids = {event_id}

    for rel in (*forward_links, *backward_links):
        if rel.id in seen_rel_ids:
            continue
        seen_rel_ids.add(rel.id)
        if not is_valid_causal_link(event.nam_dien_ra, rel.nam_dien_ra, event.id_giai_doan, rel.id_giai_doan):
            continue
        if rel.nam_dien_ra < event.nam_dien_ra:
            bucket = "TIEN_DE"
        elif rel.nam_dien_ra > event.nam_dien_ra:
            bucket = "KET_QUA"
        else:
            bucket = "DONG_THOI"

        rel_item = {
            "id": rel.id,
            "ten_sukien": rel.ten_sukien,
            "nam_dien_ra": rel.nam_dien_ra,
            "thumbnail_url": rel.thumbnail_url,
            "is_mutual": (rel.id in out_ids and rel.id in in_ids),
            "_same_era": (rel.id_giai_doan is not None and rel.id_giai_doan == event.id_giai_doan),
        }
        related_grouped[bucket].append(rel_item)
        flat_related.append(rel_item)

    def _symmetric_rank_key(item: dict):
        # Hàm xếp hạng hoàn toàn đối xứng giữa A và B: ưu tiên cạnh 2 chiều -> cùng thời kỳ -> gần năm nhất
        return (
            0 if item["is_mutual"] else 1,
            0 if item["_same_era"] else 1,
            abs(item["nam_dien_ra"] - event.nam_dien_ra),
            item["id"],
        )

    for bucket_name in ("TIEN_DE", "KET_QUA", "DONG_THOI"):
        related_grouped[bucket_name].sort(key=_symmetric_rank_key)

    def _public_rel(item: dict, source: Optional[str] = None) -> dict:
        out = {
            "id": item["id"],
            "ten_sukien": item["ten_sukien"],
            "nam_dien_ra": item["nam_dien_ra"],
            "thumbnail_url": item["thumbnail_url"],
            "is_mutual": item["is_mutual"],
        }
        if source is not None:
            out["source"] = source
        return out

    month_sort = func.coalesce(SuKien.thang_dien_ra, 99)
    day_sort = func.coalesce(SuKien.ngay_dien_ra, 99)
    fallback_window_years = 50

    if related_grouped["TIEN_DE"]:
        top_td = sorted(related_grouped["TIEN_DE"][:3], key=lambda x: (x["nam_dien_ra"], x["id"]))
        causal_tien_de = [_public_rel(item, source="DIRECT_LINK") for item in top_td]
    else:
        # Fallback Lớp 2: chỉ lấy mốc KHÁC NĂM (< năm hiện tại), trong CÙNG thời kỳ và cách <= 50 năm
        prev_q = (
            db.query(SuKien.id, SuKien.ten_sukien, SuKien.nam_dien_ra, thumb_sub.c.thumbnail_url)
            .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
            .filter(
                SuKien.nam_dien_ra < event.nam_dien_ra,
                SuKien.nam_dien_ra >= event.nam_dien_ra - fallback_window_years,
            )
        )
        if event.id_giai_doan is not None:
            prev_q = prev_q.filter(SuKien.id_giai_doan == event.id_giai_doan)
        prev_rows = (
            prev_q.order_by(SuKien.nam_dien_ra.desc(), month_sort.desc(), day_sort.desc(), SuKien.id.desc())
            .limit(2)
            .all()
        )
        causal_tien_de = [
            {
                "id": r.id,
                "ten_sukien": r.ten_sukien,
                "nam_dien_ra": r.nam_dien_ra,
                "thumbnail_url": r.thumbnail_url,
                "is_mutual": False,
                "source": "TIMELINE_CONTEXT",
            }
            for r in reversed(prev_rows)
        ]

    if related_grouped["KET_QUA"]:
        top_hq = sorted(related_grouped["KET_QUA"][:3], key=lambda x: (x["nam_dien_ra"], x["id"]))
        causal_he_qua = [_public_rel(item, source="DIRECT_LINK") for item in top_hq]
    else:
        next_q = (
            db.query(SuKien.id, SuKien.ten_sukien, SuKien.nam_dien_ra, thumb_sub.c.thumbnail_url)
            .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
            .filter(
                SuKien.nam_dien_ra > event.nam_dien_ra,
                SuKien.nam_dien_ra <= event.nam_dien_ra + fallback_window_years,
            )
        )
        if event.id_giai_doan is not None:
            next_q = next_q.filter(SuKien.id_giai_doan == event.id_giai_doan)
        next_rows = (
            next_q.order_by(SuKien.nam_dien_ra.asc(), month_sort.asc(), day_sort.asc(), SuKien.id.asc())
            .limit(2)
            .all()
        )
        causal_he_qua = [
            {
                "id": r.id,
                "ten_sukien": r.ten_sukien,
                "nam_dien_ra": r.nam_dien_ra,
                "thumbnail_url": r.thumbnail_url,
                "is_mutual": False,
                "source": "TIMELINE_CONTEXT",
            }
            for r in next_rows
        ]

    if related_grouped["DONG_THOI"]:
        causal_dong_thoi = [_public_rel(item, source="DIRECT_LINK") for item in related_grouped["DONG_THOI"][:3]]
    else:
        same_q = (
            db.query(SuKien.id, SuKien.ten_sukien, SuKien.nam_dien_ra, thumb_sub.c.thumbnail_url)
            .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
            .filter(SuKien.nam_dien_ra == event.nam_dien_ra, SuKien.id != event_id)
        )
        if event.id_giai_doan is not None:
            same_q = same_q.filter(SuKien.id_giai_doan == event.id_giai_doan)
        same_year_rows = same_q.order_by(SuKien.id.asc()).limit(2).all()
        causal_dong_thoi = [
            {
                "id": r.id,
                "ten_sukien": r.ten_sukien,
                "nam_dien_ra": r.nam_dien_ra,
                "thumbnail_url": r.thumbnail_url,
                "is_mutual": False,
                "source": "TIMELINE_CONTEXT",
            }
            for r in same_year_rows
        ]

    highlighted_content = inject_inline_event_links(event.noi_dung_chi_tiet, flat_related)
    sections = parse_article_sections(highlighted_content)
    reading_time_minutes = estimate_reading_time_minutes(event.noi_dung_chi_tiet)

    teaser_quiz = None
    try:
        q_row = (
            quiz_db.query(CauHoiQuiz)
            .filter(CauHoiQuiz.id_sukien == event_id)
            .order_by(CauHoiQuiz.id.asc())
            .first()
        )
        if q_row:
            teaser_quiz = serialize_question(q_row)
    except SQLAlchemyError:
        logger.warning("Lỗi đọc teaser_quiz cho event %s từ DB 2", event_id, exc_info=True)
        quiz_db.rollback()

    is_bookmarked = False
    if effective_user_id is not None:
        try:
            is_bookmarked = (
                quiz_db.query(DanhSachYeuThich.id_sukien)
                .filter(
                    DanhSachYeuThich.id_user == effective_user_id,
                    DanhSachYeuThich.id_sukien == event_id,
                )
                .first()
                is not None
            )
        except SQLAlchemyError:
            logger.warning("Lỗi kiểm tra bookmark trên DB 2 cho user %s event %s", effective_user_id, event_id, exc_info=True)
            quiz_db.rollback()
            is_bookmarked = False

    comment_count = 0
    try:
        comment_count = (
            quiz_db.query(func.count(BinhLuan.id))
            .filter(BinhLuan.id_sukien == event_id)
            .scalar()
            or 0
        )
    except SQLAlchemyError:
        logger.warning("Lỗi đếm bình luận trên DB 2 cho event %s", event_id, exc_info=True)
        quiz_db.rollback()
        comment_count = 0

    legacy_related = {
        k: [_public_rel(item) for item in v]
        for k, v in related_grouped.items()
        if v
    }

    event_thumbnail_url = (
        next((m.url_link for m in medias if m.loai_media == "IMAGE" and m.is_thumbnail), None)
        or next((m.url_link for m in medias if m.loai_media == "IMAGE"), None)
    )

    return {
        "id": event.id,
        "ten_sukien": event.ten_sukien,
        "thumbnail_url": event_thumbnail_url,
        "giai_doan": {
            "id": era["id"] if era else None,
            "ten_giai_doan": era["ten_giai_doan"] if era else None,
            "loai_hinh": era["loai_hinh"] if era else None,
            "nam_bat_dau": era["nam_bat_dau"] if era else None,
            "nam_ket_thuc": era["nam_ket_thuc"] if era else None,
        },
        "nam_dien_ra": event.nam_dien_ra,
        "thang_dien_ra": event.thang_dien_ra,
        "ngay_dien_ra": event.ngay_dien_ra,
        "reading_time_minutes": reading_time_minutes,
        "is_bookmarked": is_bookmarked,
        "comment_count": int(comment_count),
        "noi_dung_tom_tat": event.noi_dung_tom_tat,
        "noi_dung_chi_tiet": event.noi_dung_chi_tiet if include_raw_content else None,
        "noi_dung_chi_tiet_linked": highlighted_content if include_raw_content else None,
        "sections": sections,
        "teaser_quiz": teaser_quiz,
        "causal_flow": {
            "era_flow": era_flow,
            "tien_de": causal_tien_de,
            "he_qua": causal_he_qua,
            "dong_thoi": causal_dong_thoi,
        },
        "media": [
            {
                "id": m.id,
                "loai_media": m.loai_media,
                "url_link": m.url_link,
                "tieu_de": m.tieu_de,
                "is_thumbnail": m.is_thumbnail,
                "nguon_goc": m.nguon_goc,
            }
            for m in medias
        ],
        "lien_ket_su_kien": legacy_related,
    }


# 4. ĐỒNG BỘ OFFLINE-FIRST CHO ROOM DATABASE (MỞ DB SESSION BÊN TRONG LOCK + CHỐNG CACHE POISONING)
@app.get("/api/v1/sync/offline-pack", tags=["Offline Sync (Room DB)"])
def get_offline_sync_pack(
    request: Request,
    since_year: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Tùy chọn lọc từ một năm cụ thể nếu muốn tải từng phần"),
):
    now_mono = time.monotonic()
    # Kiểm tra cache trước khi mở bất kỳ kết nối DB nào (tránh giữ connection trước lock)
    if since_year is None and _OFFLINE_PACK_CACHE["data"] is not None and now_mono < _OFFLINE_PACK_CACHE["expires_at"]:
        return _OFFLINE_PACK_CACHE["data"]
    if since_year is not None:
        cached_partial = _OFFLINE_PARTIAL_CACHE.get(since_year)
        if cached_partial is not None and now_mono < cached_partial["expires_at"]:
            return cached_partial["data"]
        check_rate_limit(request, "offline_pack_partial", max_calls=15, window_sec=60)

    with _OFFLINE_PACK_LOCK:
        now_mono = time.monotonic()
        if since_year is None and _OFFLINE_PACK_CACHE["data"] is not None and now_mono < _OFFLINE_PACK_CACHE["expires_at"]:
            return _OFFLINE_PACK_CACHE["data"]
        if since_year is not None:
            cached_partial = _OFFLINE_PARTIAL_CACHE.get(since_year)
            if cached_partial is not None and now_mono < cached_partial["expires_at"]:
                return cached_partial["data"]

        db = deps.SessionLocal()
        quiz_db = deps.QuizSessionLocal()
        quiz_db_ok = True
        try:
            eras = db.query(GiaiDoanLichSu).order_by(GiaiDoanLichSu.nam_bat_dau.asc(), GiaiDoanLichSu.id.asc()).all()

            thumb_sub = get_thumbnail_subquery(db)
            ev_query = (
                db.query(
                    SuKien.id,
                    SuKien.id_giai_doan,
                    SuKien.ten_sukien,
                    SuKien.nam_dien_ra,
                    SuKien.thang_dien_ra,
                    SuKien.ngay_dien_ra,
                    SuKien.noi_dung_tom_tat,
                    SuKien.noi_dung_chi_tiet,
                    thumb_sub.c.thumbnail_url,
                )
                .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
            )
            if since_year is not None:
                ev_query = ev_query.filter(SuKien.nam_dien_ra >= since_year)

            events = (
                ev_query.order_by(
                    SuKien.nam_dien_ra.asc(),
                    SuKien.thang_dien_ra.asc().nulls_last(),
                    SuKien.ngay_dien_ra.asc().nulls_last(),
                    SuKien.id.asc(),
                )
                .all()
            )

            links_query = db.query(
                LienKetSuKien.id_sukien_goc,
                LienKetSuKien.id_sukien_lien_quan,
                LienKetSuKien.loai_lien_ket,
            )
            if since_year is not None:
                event_ids = [ev.id for ev in events]
                links = (
                    links_query.filter(
                        LienKetSuKien.id_sukien_goc.in_(event_ids),
                        LienKetSuKien.id_sukien_lien_quan.in_(event_ids),
                    ).all()
                    if event_ids
                    else []
                )
                try:
                    cau_hoi_quiz_list = (
                        quiz_db.query(CauHoiQuiz)
                        .filter(CauHoiQuiz.id_sukien.in_(event_ids))
                        .order_by(CauHoiQuiz.id.asc())
                        .all()
                        if event_ids
                        else []
                    )
                except SQLAlchemyError:
                    logger.warning("DB 2 lỗi khi tải cau_hoi_quiz cho offline-pack (since_year=%s)", since_year, exc_info=True)
                    quiz_db.rollback()
                    cau_hoi_quiz_list = []
                    quiz_db_ok = False
            else:
                links = links_query.all()
                try:
                    cau_hoi_quiz_list = quiz_db.query(CauHoiQuiz).order_by(CauHoiQuiz.id.asc()).all()
                except SQLAlchemyError:
                    logger.warning("DB 2 lỗi khi tải cau_hoi_quiz cho offline-pack toàn phần", exc_info=True)
                    quiz_db.rollback()
                    cau_hoi_quiz_list = []
                    quiz_db_ok = False

            try:
                cau_hoi_list = quiz_db.query(CauHoiOnTap).order_by(CauHoiOnTap.id.asc()).all()
            except SQLAlchemyError:
                logger.warning("DB 2 lỗi khi tải cau_hoi_on_tap cho offline-pack", exc_info=True)
                quiz_db.rollback()
                cau_hoi_list = []
                quiz_db_ok = False

            # Lọc bỏ cạnh Navbox cách quá xa năm, chuẩn hóa chiều và đồng bộ đối xứng 2 chiều cho Room DB offline
            event_meta_map = {ev.id: (ev.nam_dien_ra, ev.id_giai_doan) for ev in events}
            symmetric_links: dict[tuple[int, int], str] = {}

            def _dir_type(src_y: int, dst_y: int) -> str:
                if dst_y < src_y:
                    return "TIEN_DE"
                if dst_y > src_y:
                    return "KET_QUA"
                return "DONG_THOI"

            for lk in links:
                if lk.id_sukien_goc == lk.id_sukien_lien_quan:
                    continue
                src_meta = event_meta_map.get(lk.id_sukien_goc)
                dst_meta = event_meta_map.get(lk.id_sukien_lien_quan)
                if not src_meta or not dst_meta:
                    continue
                src_y, src_era = src_meta
                dst_y, dst_era = dst_meta
                if not is_valid_causal_link(src_y, dst_y, src_era, dst_era):
                    continue
                symmetric_links[(lk.id_sukien_goc, lk.id_sukien_lien_quan)] = _dir_type(src_y, dst_y)
                symmetric_links[(lk.id_sukien_lien_quan, lk.id_sukien_goc)] = _dir_type(dst_y, src_y)

            payload = {
                "synced_at": int(time.time()),
                "quiz_sync_complete": quiz_db_ok,
                "total_eras": len(eras),
                "total_events": len(events),
                "total_cau_hoi_quiz": len(cau_hoi_quiz_list),
                "total_cau_hoi": len(cau_hoi_list),
                "eras": [
                    {
                        "id": era.id,
                        "ten_giai_doan": era.ten_giai_doan,
                        "nam_bat_dau": era.nam_bat_dau,
                        "nam_ket_thuc": era.nam_ket_thuc,
                        "loai_hinh": era.loai_hinh,
                        "mo_ta": era.mo_ta_ngan,
                    }
                    for era in eras
                ],
                "events": [
                    {
                        "id": ev.id,
                        "id_giai_doan": ev.id_giai_doan,
                        "ten_sukien": ev.ten_sukien,
                        "nam_dien_ra": ev.nam_dien_ra,
                        "thang_dien_ra": ev.thang_dien_ra,
                        "ngay_dien_ra": ev.ngay_dien_ra,
                        "noi_dung_tom_tat": ev.noi_dung_tom_tat,
                        "noi_dung_chi_tiet": ev.noi_dung_chi_tiet,
                        "thumbnail_url": ev.thumbnail_url,
                    }
                    for ev in events
                ],
                "links": [
                    {
                        "id_sukien_goc": src_id,
                        "id_sukien_lien_quan": dst_id,
                        "loai_lien_ket": ltype,
                    }
                    for (src_id, dst_id), ltype in symmetric_links.items()
                ],
                "cau_hoi_quiz": [serialize_question(q) for q in cau_hoi_quiz_list],
                "cau_hoi_on_tap": [serialize_question(q) for q in cau_hoi_list],
            }
        finally:
            db.close()
            quiz_db.close()

        # Chỉ lưu vào cache khi dữ liệu DB 2 đầy đủ để tránh đầu độc cache 30 phút
        if quiz_db_ok:
            if since_year is None:
                _OFFLINE_PACK_CACHE["data"] = payload
                _OFFLINE_PACK_CACHE["expires_at"] = now_mono + 1800
            else:
                expired_keys = [k for k, v in _OFFLINE_PARTIAL_CACHE.items() if now_mono >= v["expires_at"]]
                for k in expired_keys:
                    del _OFFLINE_PARTIAL_CACHE[k]
                if len(_OFFLINE_PARTIAL_CACHE) >= _OFFLINE_PARTIAL_MAX_ENTRIES:
                    oldest_key = min(_OFFLINE_PARTIAL_CACHE, key=lambda k: _OFFLINE_PARTIAL_CACHE[k]["expires_at"])
                    del _OFFLINE_PARTIAL_CACHE[oldest_key]
                _OFFLINE_PARTIAL_CACHE[since_year] = {"data": payload, "expires_at": now_mono + 300}

        return payload


# 5. ĐĂNG KÝ CÁC ROUTER
app.include_router(auth_router)
app.include_router(quiz_comments_router)
app.include_router(bookmarks_router)
app.include_router(home_context_router)
