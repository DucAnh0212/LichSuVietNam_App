import logging
import os
import re
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, sessionmaker

from database_config import (
    GiaiDoanLichSu,
    LienKetSuKien,
    SuKien,
    engine,
    get_thumbnail_subquery,
    quiz_engine,
)

logger = logging.getLogger(__name__)

# Giới hạn số nguyên 32-bit (INT4) và 64-bit (BIGINT) của PostgreSQL để tránh DataError 500
PG_INT_MIN = -2_147_483_648
PG_INT_MAX = 2_147_483_647
PG_BIGINT_MAX = 9_223_372_036_854_775_807
_VN_TZ = timezone(timedelta(hours=7))


def format_relative_time_vi(dt: Optional[datetime]) -> Optional[str]:
    """Định dạng thời gian thân thiện tiếng Việt (VD: Vừa xong, 5 phút trước, 14/12/2026 20:15)."""
    if dt is None:
        return None
    aware_dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    now_utc = datetime.now(timezone.utc)
    diff_sec = int((now_utc - aware_dt).total_seconds())
    if diff_sec < 60:
        return "Vừa xong"
    if diff_sec < 3600:
        return f"{diff_sec // 60} phút trước"
    if diff_sec < 86400:
        return f"{diff_sec // 3600} giờ trước"
    if diff_sec < 7 * 86400:
        return f"{diff_sec // 86400} ngày trước"
    return aware_dt.astimezone(_VN_TZ).strftime("%d/%m/%Y %H:%M")

# Ngưỡng khoảng cách năm tối đa cho liên kết nhân-quả (lọc nhiễu Wiki Navbox liên kết cách hàng trăm năm)
MAX_CAUSAL_LINK_YEAR_GAP = 80
MAX_SAME_ERA_LINK_YEAR_GAP = 150


def is_valid_causal_link(
    src_year: Optional[int],
    dst_year: Optional[int],
    src_era_id: Optional[int] = None,
    dst_era_id: Optional[int] = None,
) -> bool:
    if src_year is None or dst_year is None:
        return False
    gap = abs(src_year - dst_year)
    if src_era_id is not None and src_era_id == dst_era_id:
        return gap <= MAX_SAME_ERA_LINK_YEAR_GAP
    return gap <= MAX_CAUSAL_LINK_YEAR_GAP

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
QuizSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=quiz_engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_quiz_db():
    db = QuizSessionLocal()
    try:
        yield db
    finally:
        db.close()


# Bộ giới hạn tần suất theo IP (an toàn trước giả mạo X-Forwarded-For và giới hạn RAM)
# shortcut: in-memory rate limiter is per-process; move to Redis when running multiple workers
_RATE_LIMIT_BUCKETS: dict[str, tuple[deque, int]] = {}
_RATE_LIMIT_MAX_BUCKETS = 2000
_RATE_LIMIT_LOCK = threading.Lock()


def _get_client_ip(request: Optional[Request]) -> str:
    if request is None:
        return "local"
    if os.getenv("TRUST_PROXY_HEADERS") == "1" and hasattr(request, "headers"):
        xff = request.headers.get("x-forwarded-for")
        if xff:
            first_ip = xff.split(",")[0].strip()
            if first_ip:
                return first_ip
    client = getattr(request, "client", None)
    return client.host if client and getattr(client, "host", None) else "unknown"


def check_rate_limit(request: Optional[Request], scope: str, max_calls: int, window_sec: int) -> None:
    now = time.monotonic()
    key = f"{scope}:{_get_client_ip(request)}"
    with _RATE_LIMIT_LOCK:
        if len(_RATE_LIMIT_BUCKETS) >= _RATE_LIMIT_MAX_BUCKETS and key not in _RATE_LIMIT_BUCKETS:
            stale = [
                k for k, (dq, w) in _RATE_LIMIT_BUCKETS.items()
                if not dq or (now - dq[-1]) > w
            ]
            for k in stale:
                del _RATE_LIMIT_BUCKETS[k]
            # Nếu vẫn vượt trần (ví dụ bị flood nhiều IP), loại bớt bucket cũ nhất
            if len(_RATE_LIMIT_BUCKETS) >= _RATE_LIMIT_MAX_BUCKETS:
                oldest_key = min(
                    _RATE_LIMIT_BUCKETS,
                    key=lambda k: _RATE_LIMIT_BUCKETS[k][0][-1] if _RATE_LIMIT_BUCKETS[k][0] else 0.0,
                )
                del _RATE_LIMIT_BUCKETS[oldest_key]

        entry = _RATE_LIMIT_BUCKETS.get(key)
        if entry is None:
            dq: deque = deque()
            _RATE_LIMIT_BUCKETS[key] = (dq, window_sec)
        else:
            dq, _ = entry
            _RATE_LIMIT_BUCKETS[key] = (dq, window_sec)

        while dq and (now - dq[0]) > window_sec:
            dq.popleft()

        if len(dq) >= max_calls:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Quá nhiều yêu cầu, vui lòng thử lại sau ít phút",
            )
        dq.append(now)


def reset_rate_limits() -> None:
    with _RATE_LIMIT_LOCK:
        _RATE_LIMIT_BUCKETS.clear()


# Bộ từ khóa lọc chủ đề lịch sử dùng chung cho Timeline stream và Search
THEME_KEYWORDS = {
    "battle": (
        "trận",
        "chiến dịch",
        "chiến thắng",
        "đại phá",
        "kháng chiến",
        "tấn công",
        "phản công",
        "bao vây",
        "tổng tiến công",
    ),
    "uprising": (
        "khởi nghĩa",
        "cách mạng",
        "phong trào",
        "biểu tình",
        "nổi dậy",
        "đấu tranh",
    ),
    "dynasty": (
        "nhà ",
        "triều ",
        "lên ngôi",
        "dời đô",
        "cải cách",
        "xưng đế",
        "xưng vương",
        "quốc hiệu",
        "thành lập nước",
    ),
    "culture": (
        "văn hóa",
        "giáo dục",
        "văn miếu",
        "quốc tử giám",
        "khoa cử",
        "chữ ",
        "hiệp định",
        "tuyên ngôn",
        "hiến pháp",
        "hội nghị",
    ),
}


def normalize_theme(theme: Optional[str]) -> Optional[str]:
    if theme is None:
        return None
    cleaned = theme.strip().lower()
    if not cleaned or cleaned == "all":
        return None
    if cleaned not in THEME_KEYWORDS:
        valid = ", ".join(("all", *THEME_KEYWORDS.keys()))
        raise HTTPException(
            status_code=400,
            detail=f"Giá trị theme không hợp lệ. Chỉ hỗ trợ: {valid}",
        )
    return cleaned


def apply_theme_filter(query, theme: Optional[str]):
    normalized = normalize_theme(theme)
    if not normalized:
        return query
    clauses = []
    for kw in THEME_KEYWORDS[normalized]:
        pattern = f"%{kw}%"
        clauses.append(SuKien.ten_sukien.ilike(pattern))
        clauses.append(SuKien.noi_dung_tom_tat.ilike(pattern))
    return query.filter(or_(*clauses))


def parse_year_query(clean_q: str) -> Optional[int]:
    if clean_q and re.fullmatch(r"-?[0-9]+", clean_q):
        candidate = int(clean_q)
        if PG_INT_MIN <= candidate <= PG_INT_MAX:
            return candidate
    return None


def escape_ilike(clean_q: str) -> str:
    escaped = clean_q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def base_event_card_query(db: Session, thumb_sub=None):
    if thumb_sub is None:
        thumb_sub = get_thumbnail_subquery(db)
    return (
        db.query(
            SuKien.id,
            SuKien.id_giai_doan,
            GiaiDoanLichSu.ten_giai_doan,
            GiaiDoanLichSu.loai_hinh,
            SuKien.ten_sukien,
            SuKien.nam_dien_ra,
            SuKien.thang_dien_ra,
            SuKien.ngay_dien_ra,
            SuKien.noi_dung_tom_tat,
            thumb_sub.c.thumbnail_url,
        )
        .outerjoin(GiaiDoanLichSu, SuKien.id_giai_doan == GiaiDoanLichSu.id)
        .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
    )


def serialize_era_brief(era) -> Optional[dict]:
    if era is None:
        return None
    if isinstance(era, dict):
        return {
            "id": era["id"],
            "ten_giai_doan": era["ten_giai_doan"],
            "nam_bat_dau": era["nam_bat_dau"],
            "nam_ket_thuc": era["nam_ket_thuc"],
            "loai_hinh": era["loai_hinh"],
            "mo_ta": era.get("mo_ta"),
        }
    return {
        "id": era.id,
        "ten_giai_doan": era.ten_giai_doan,
        "nam_bat_dau": era.nam_bat_dau,
        "nam_ket_thuc": era.nam_ket_thuc,
        "loai_hinh": era.loai_hinh,
        "mo_ta": era.mo_ta_ngan,
    }


def serialize_event_card(row) -> dict:
    return {
        "id": row.id,
        "id_giai_doan": row.id_giai_doan,
        "ten_giai_doan": getattr(row, "ten_giai_doan", None),
        "loai_hinh": getattr(row, "loai_hinh", None),
        "ten_sukien": row.ten_sukien,
        "nam_dien_ra": row.nam_dien_ra,
        "thang_dien_ra": getattr(row, "thang_dien_ra", None),
        "ngay_dien_ra": getattr(row, "ngay_dien_ra", None),
        "noi_dung_tom_tat": getattr(row, "noi_dung_tom_tat", None),
        "thumbnail_url": getattr(row, "thumbnail_url", None),
    }


def serialize_question(q) -> dict:
    return {
        "id": q.id,
        "id_sukien": q.id_sukien,
        "cau_hoi": q.cau_hoi,
        "dap_an_a": q.dap_an_a,
        "dap_an_b": q.dap_an_b,
        "dap_an_c": q.dap_an_c,
        "dap_an_d": q.dap_an_d,
        "dap_an_dung": q.dap_an_dung,
        "giai_thich": q.giai_thich,
    }


# Bộ nhớ đệm dùng chung (giảm lặp truy vấn giai đoạn và sự kiện nổi bật)
# shortcut: in-memory TTL caches are per-process; move to Redis when running multiple workers
_OVERVIEW_CACHE = {"data": None, "expires_at": 0.0}
_OVERVIEW_LOCK = threading.Lock()

_FEATURED_CACHE = {"data": None, "expires_at": 0.0}
_FEATURED_LOCK = threading.Lock()
_FEATURED_CACHE_SIZE = 20


def get_cached_overview_base(db: Session) -> list[dict]:
    now = time.monotonic()
    if _OVERVIEW_CACHE["data"] is not None and now < _OVERVIEW_CACHE["expires_at"]:
        return _OVERVIEW_CACHE["data"]

    with _OVERVIEW_LOCK:
        now = time.monotonic()
        if _OVERVIEW_CACHE["data"] is not None and now < _OVERVIEW_CACHE["expires_at"]:
            return _OVERVIEW_CACHE["data"]

        eras = (
            db.query(GiaiDoanLichSu)
            .order_by(GiaiDoanLichSu.nam_bat_dau.asc(), GiaiDoanLichSu.id.asc())
            .all()
        )
        era_stats = (
            db.query(
                SuKien.id_giai_doan,
                func.count(SuKien.id).label("so_su_kien"),
                func.min(SuKien.nam_dien_ra).label("nam_dau_tien"),
                func.max(SuKien.nam_dien_ra).label("nam_cuoi_cung"),
            )
            .group_by(SuKien.id_giai_doan)
            .all()
        )
        stats_map = {row.id_giai_doan: row for row in era_stats}

        result = [
            {
                "id": era.id,
                "ten_giai_doan": era.ten_giai_doan,
                "nam_bat_dau": era.nam_bat_dau,
                "nam_ket_thuc": era.nam_ket_thuc,
                "loai_hinh": era.loai_hinh,
                "mo_ta": era.mo_ta_ngan,
                "so_su_kien": stats_map[era.id].so_su_kien if era.id in stats_map else 0,
                "first_event_year": stats_map[era.id].nam_dau_tien if era.id in stats_map else era.nam_bat_dau,
                "last_event_year": stats_map[era.id].nam_cuoi_cung if era.id in stats_map else era.nam_ket_thuc,
                "completed_events_count": 0,
                "progress_percent": 0.0,
            }
            for era in eras
        ]
        _OVERVIEW_CACHE["data"] = result
        _OVERVIEW_CACHE["expires_at"] = now + 600
        return result


def get_era_flow_for_era_id(db: Session, era_id: Optional[int]) -> dict:
    if era_id is None:
        return {"previous_era": None, "current_era": None, "next_era": None}
    ordered_eras = get_cached_overview_base(db)
    for idx, era in enumerate(ordered_eras):
        if era["id"] == era_id:
            prev_era = ordered_eras[idx - 1] if idx > 0 else None
            next_era = ordered_eras[idx + 1] if idx + 1 < len(ordered_eras) else None
            return {
                "previous_era": serialize_era_brief(prev_era),
                "current_era": serialize_era_brief(era),
                "next_era": serialize_era_brief(next_era),
            }
    return {"previous_era": None, "current_era": None, "next_era": None}


def get_cached_featured_events(db: Session, limit: int) -> list[dict]:
    now = time.monotonic()
    if _FEATURED_CACHE["data"] is not None and now < _FEATURED_CACHE["expires_at"]:
        return [dict(item) for item in _FEATURED_CACHE["data"][:limit]]

    with _FEATURED_LOCK:
        now = time.monotonic()
        if _FEATURED_CACHE["data"] is not None and now < _FEATURED_CACHE["expires_at"]:
            return [dict(item) for item in _FEATURED_CACHE["data"][:limit]]

        thumb_sub = get_thumbnail_subquery(db)
        link_counts_sub = (
            db.query(
                LienKetSuKien.id_sukien_goc.label("ev_id"),
                func.count(LienKetSuKien.id_sukien_lien_quan).label("link_cnt"),
            )
            .group_by(LienKetSuKien.id_sukien_goc)
            .subquery()
        )
        rows = (
            base_event_card_query(db, thumb_sub=thumb_sub)
            .outerjoin(link_counts_sub, link_counts_sub.c.ev_id == SuKien.id)
            .filter(SuKien.nam_dien_ra <= 2020)
            .order_by(
                thumb_sub.c.thumbnail_url.is_(None).asc(),
                func.coalesce(link_counts_sub.c.link_cnt, 0).desc(),
                SuKien.id.asc(),
            )
            .limit(_FEATURED_CACHE_SIZE)
            .all()
        )
        items = [serialize_event_card(r) for r in rows]
        _FEATURED_CACHE["data"] = items
        _FEATURED_CACHE["expires_at"] = now + 900
        return [dict(item) for item in items[:limit]]


def invalidate_shared_caches() -> None:
    with _OVERVIEW_LOCK:
        _OVERVIEW_CACHE["data"] = None
        _OVERVIEW_CACHE["expires_at"] = 0.0
    with _FEATURED_LOCK:
        _FEATURED_CACHE["data"] = None
        _FEATURED_CACHE["expires_at"] = 0.0
