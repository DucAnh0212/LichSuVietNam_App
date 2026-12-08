import calendar
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from auth_utils import (
    assert_same_user,
    get_current_user,
    get_optional_current_user,
    resolve_optional_user_id,
)
from database_config import (
    CauHoiOnTap,
    DanhSachYeuThich,
    GiaiDoanLichSu,
    KetQuaQuiz,
    LienKetSuKien,
    SuKien,
    TienTrinhDoc,
    User,
)
from deps import (
    PG_INT_MAX,
    PG_INT_MIN,
    apply_theme_filter,
    base_event_card_query,
    check_rate_limit,
    escape_ilike,
    get_cached_featured_events,
    get_cached_overview_base,
    get_db,
    get_era_flow_for_era_id,
    get_quiz_db,
    get_thumbnail_subquery,
    normalize_theme,
    parse_year_query,
    serialize_era_brief,
    serialize_event_card,
    serialize_question,
)

logger = logging.getLogger(__name__)

router = APIRouter()

VN_TZ = timezone(timedelta(hours=7))

_ERA_CONTEXT_CACHE: dict[int, dict] = {}  # era_id -> {"data": dict, "expires_at": float}
_ERA_CONTEXT_MAX_ENTRIES = 32
_ERA_CONTEXT_LOCK = threading.Lock()


def clear_era_context_cache() -> None:
    with _ERA_CONTEXT_LOCK:
        _ERA_CONTEXT_CACHE.clear()


class BookmarkToggleRequest(BaseModel):
    id_user: Optional[uuid.UUID] = None
    id_sukien: int = Field(..., ge=PG_INT_MIN, le=PG_INT_MAX)


def _fetch_era_boundary_events(db: Session, era_id: int, take_last: bool, limit: int = 2) -> list:
    month_sort = func.coalesce(SuKien.thang_dien_ra, 99)
    day_sort = func.coalesce(SuKien.ngay_dien_ra, 99)
    q = base_event_card_query(db).filter(SuKien.id_giai_doan == era_id)
    if take_last:
        rows = (
            q.order_by(SuKien.nam_dien_ra.desc(), month_sort.desc(), day_sort.desc(), SuKien.id.desc())
            .limit(limit)
            .all()
        )
        rows = list(reversed(rows))
    else:
        rows = (
            q.order_by(SuKien.nam_dien_ra.asc(), month_sort.asc(), day_sort.asc(), SuKien.id.asc())
            .limit(limit)
            .all()
        )
    return [serialize_event_card(r) for r in rows]


def search_events_rows(
    db: Session,
    clean_q: str,
    era_id: Optional[int],
    from_year: Optional[int],
    to_year: Optional[int],
    normalized_theme: Optional[str],
    limit: int,
    matched_era_ids: Optional[list[int]] = None,
) -> list[dict]:
    """Hàm tìm kiếm sự kiện dùng chung giữa /events/search và /timeline/search."""
    ev_query = base_event_card_query(db)
    if era_id is not None:
        ev_query = ev_query.filter(SuKien.id_giai_doan == era_id)
    if from_year is not None:
        ev_query = ev_query.filter(SuKien.nam_dien_ra >= from_year)
    if to_year is not None:
        ev_query = ev_query.filter(SuKien.nam_dien_ra <= to_year)
    if normalized_theme:
        ev_query = apply_theme_filter(ev_query, normalized_theme)

    if clean_q:
        year_val = parse_year_query(clean_q)
        if year_val is not None:
            ev_query = ev_query.filter(SuKien.nam_dien_ra == year_val)
        else:
            keyword = escape_ilike(clean_q)
            text_conds = [
                SuKien.ten_sukien.ilike(keyword, escape="\\"),
                SuKien.noi_dung_tom_tat.ilike(keyword, escape="\\"),
            ]
            if matched_era_ids:
                text_conds.append(SuKien.id_giai_doan.in_(matched_era_ids))
            ev_query = ev_query.filter(or_(*text_conds))

    rows = ev_query.order_by(SuKien.nam_dien_ra.asc(), SuKien.id.asc()).limit(limit).all()
    return [serialize_event_card(r) for r in rows]


# 1. HỒ SƠ THỜI ĐẠI KÈM TIỀN ĐỀ - CỘT MỐC XƯƠNG SỐNG - KẾ THỪA (MỤC 2A)
@router.get("/api/v1/eras/{era_id}/context", tags=["Eras & Causal Flow"])
def get_era_context(
    era_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    db: Session = Depends(get_db),
):
    """Trả Hồ sơ Thời đại chuẩn hóa: Tiền nhiệm, 3 mốc xương sống (Mở đầu/Tiêu biểu/Khép lại) và Kế thừa."""
    now = time.monotonic()
    cached = _ERA_CONTEXT_CACHE.get(era_id)
    if cached is not None and now < cached["expires_at"]:
        return cached["data"]

    with _ERA_CONTEXT_LOCK:
        now = time.monotonic()
        cached = _ERA_CONTEXT_CACHE.get(era_id)
        if cached is not None and now < cached["expires_at"]:
            return cached["data"]

        ordered_eras = get_cached_overview_base(db)
        target_idx = next((i for i, e in enumerate(ordered_eras) if e["id"] == era_id), None)
        if target_idx is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy giai đoạn lịch sử này")

        current_era = ordered_eras[target_idx]
        prev_era = ordered_eras[target_idx - 1] if target_idx > 0 else None
        next_era = ordered_eras[target_idx + 1] if target_idx + 1 < len(ordered_eras) else None

        month_sort = func.coalesce(SuKien.thang_dien_ra, 99)
        day_sort = func.coalesce(SuKien.ngay_dien_ra, 99)
        era_events = (
            base_event_card_query(db)
            .filter(SuKien.id_giai_doan == era_id)
            .order_by(SuKien.nam_dien_ra.asc(), month_sort.asc(), day_sort.asc(), SuKien.id.asc())
            .all()
        )

        opening_event = serialize_event_card(era_events[0]) if era_events else None
        closing_event = serialize_event_card(era_events[-1]) if len(era_events) >= 2 else None

        # Chọn mốc tiêu biểu: sự kiện có tổng số liên kết nhân-quả cao nhất trong giai đoạn
        highlight_event = None
        if era_events:
            era_ev_ids = [ev.id for ev in era_events]
            degree_map = {ev_id: 0 for ev_id in era_ev_ids}
            out_counts = (
                db.query(LienKetSuKien.id_sukien_goc, func.count(LienKetSuKien.id_sukien_lien_quan))
                .filter(LienKetSuKien.id_sukien_goc.in_(era_ev_ids))
                .group_by(LienKetSuKien.id_sukien_goc)
                .all()
            )
            for ev_id, cnt in out_counts:
                degree_map[ev_id] = degree_map.get(ev_id, 0) + cnt

            in_counts = (
                db.query(LienKetSuKien.id_sukien_lien_quan, func.count(LienKetSuKien.id_sukien_goc))
                .filter(LienKetSuKien.id_sukien_lien_quan.in_(era_ev_ids))
                .group_by(LienKetSuKien.id_sukien_lien_quan)
                .all()
            )
            for ev_id, cnt in in_counts:
                degree_map[ev_id] = degree_map.get(ev_id, 0) + cnt

            # Nếu có >= 3 sự kiện, ưu tiên chọn sự kiện ở giữa để đủ 3 mốc khác nhau
            candidates = era_events[1:-1] if len(era_events) >= 3 else era_events
            best_ev = max(
                candidates,
                key=lambda ev: (degree_map.get(ev.id, 0), 1 if ev.thumbnail_url else 0, -ev.id),
            )
            highlight_event = serialize_event_card(best_ev)
            highlight_event["link_count"] = degree_map.get(best_ev.id, 0)

        prev_payload = None
        if prev_era is not None:
            prev_payload = serialize_era_brief(prev_era)
            prev_payload["transition_events"] = _fetch_era_boundary_events(
                db, prev_era["id"], take_last=True, limit=2
            )

        next_payload = None
        if next_era is not None:
            next_payload = serialize_era_brief(next_era)
            next_payload["opening_events"] = _fetch_era_boundary_events(
                db, next_era["id"], take_last=False, limit=2
            )

        current_payload = serialize_era_brief(current_era)
        current_payload["so_su_kien"] = len(era_events)
        current_payload["backbone_events"] = {
            "opening": opening_event,
            "highlight": highlight_event,
            "closing": closing_event,
        }

        result = {
            "previous_era": prev_payload,
            "current_era": current_payload,
            "next_era": next_payload,
        }

        expired = [k for k, v in _ERA_CONTEXT_CACHE.items() if now >= v["expires_at"]]
        for k in expired:
            del _ERA_CONTEXT_CACHE[k]
        if len(_ERA_CONTEXT_CACHE) >= _ERA_CONTEXT_MAX_ENTRIES:
            oldest = min(_ERA_CONTEXT_CACHE, key=lambda k: _ERA_CONTEXT_CACHE[k]["expires_at"])
            del _ERA_CONTEXT_CACHE[oldest]
        _ERA_CONTEXT_CACHE[era_id] = {"data": result, "expires_at": now + 1800}
        return result


# 2. TÌM KIẾM ĐA TẦNG CHO MÀN HÌNH DÒNG THỜI GIAN (TRẢ CẢ THỜI ĐẠI + SỰ KIỆN)
@router.get("/api/v1/timeline/search", tags=["Timeline (Pinch-to-Zoom)"])
def search_timeline_multi_tier(
    q: Optional[str] = Query(None, max_length=100, description="Từ khóa triều đại, sự kiện hoặc số năm (VD: Nhà Lý, 1010, -258)"),
    era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX),
    from_year: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX),
    to_year: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX),
    theme: Optional[str] = Query(None, description="Lọc chủ đề: all, battle, uprising, dynasty, culture"),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Tìm kiếm đa tầng trên Timeline: trả Hồ sơ Thời đại khớp (kèm Tiền nhiệm/Kế thừa) và danh sách Sự kiện."""
    normalized_theme = normalize_theme(theme)
    clean_q = q.strip() if q else ""
    year_val = parse_year_query(clean_q)

    # 1. Tìm Thời đại khớp từ khóa hoặc chứa năm tìm kiếm từ cache dùng chung (0 query thừa)
    matched_eras = []
    if clean_q or era_id is not None:
        ordered_eras = get_cached_overview_base(db)
        lower_q = clean_q.lower()
        for idx, era in enumerate(ordered_eras):
            is_match = False
            if era_id is not None and era["id"] == era_id:
                is_match = True
            elif year_val is not None:
                is_match = era["nam_bat_dau"] <= year_val <= era["nam_ket_thuc"]
            elif lower_q:
                name_text = (era["ten_giai_doan"] or "").lower()
                desc_text = (era.get("mo_ta") or "").lower()
                is_match = (lower_q in name_text) or (lower_q in desc_text)

            if is_match:
                era_item = serialize_era_brief(era)
                era_item["so_su_kien"] = era["so_su_kien"]
                era_item["previous_era"] = serialize_era_brief(ordered_eras[idx - 1]) if idx > 0 else None
                era_item["next_era"] = (
                    serialize_era_brief(ordered_eras[idx + 1]) if idx + 1 < len(ordered_eras) else None
                )
                matched_eras.append(era_item)

    # 2. Tìm Sự kiện khớp từ khóa/năm/giai đoạn/chủ đề
    matched_era_ids = [e["id"] for e in matched_eras] if (clean_q and year_val is None) else None
    events = search_events_rows(
        db=db,
        clean_q=clean_q,
        era_id=era_id,
        from_year=from_year,
        to_year=to_year,
        normalized_theme=normalized_theme,
        limit=limit,
        matched_era_ids=matched_era_ids,
    )

    return {
        "query": clean_q or None,
        "theme": normalized_theme or "all",
        "total_eras": len(matched_eras),
        "total_events": len(events),
        "matched_eras": matched_eras,
        "events": events,
    }


# 3. DANH SÁCH YÊU THÍCH (BOOKMARKS)
@router.post("/api/v1/bookmarks/toggle", tags=["Bookmarks (Danh sách yêu thích)"])
def toggle_bookmark(
    req: BookmarkToggleRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Lưu hoặc bỏ lưu một sự kiện vào bảng danh_sach_yeu_thich của người dùng đang đăng nhập."""
    check_rate_limit(request, "bookmarks_toggle", max_calls=60, window_sec=60)
    user_id = assert_same_user(current_user, req.id_user)

    if not db.query(SuKien.id).filter(SuKien.id == req.id_sukien).first():
        raise HTTPException(status_code=404, detail="Không tìm thấy sự kiện")

    try:
        existing = (
            db.query(DanhSachYeuThich)
            .filter(
                DanhSachYeuThich.id_user == user_id,
                DanhSachYeuThich.id_sukien == req.id_sukien,
            )
            .first()
        )
        if existing:
            db.delete(existing)
            db.commit()
            return {
                "bookmarked": False,
                "message": "Đã bỏ lưu sự kiện khỏi danh sách yêu thích",
                "id_user": str(user_id),
                "id_sukien": req.id_sukien,
            }

        new_bm = DanhSachYeuThich(id_user=user_id, id_sukien=req.id_sukien)
        db.add(new_bm)
        db.commit()
        return {
            "bookmarked": True,
            "message": "Đã lưu sự kiện vào danh sách yêu thích",
            "id_user": str(user_id),
            "id_sukien": req.id_sukien,
        }
    except IntegrityError:
        db.rollback()
        return {
            "bookmarked": True,
            "message": "Sự kiện đã nằm trong danh sách yêu thích",
            "id_user": str(user_id),
            "id_sukien": req.id_sukien,
        }
    except SQLAlchemyError:
        logger.exception("Lỗi cập nhật danh_sach_yeu_thich cho user %s", user_id)
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Không thể cập nhật danh sách yêu thích",
        )


@router.get("/api/v1/bookmarks/{user_id}", tags=["Bookmarks (Danh sách yêu thích)"])
def get_user_bookmarks(
    user_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Lấy danh sách các sự kiện lịch sử người dùng đã lưu yêu thích."""
    assert_same_user(current_user, user_id)

    thumb_sub = get_thumbnail_subquery(db)
    try:
        rows = (
            db.query(
                DanhSachYeuThich.created_at,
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
            .join(SuKien, DanhSachYeuThich.id_sukien == SuKien.id)
            .outerjoin(GiaiDoanLichSu, SuKien.id_giai_doan == GiaiDoanLichSu.id)
            .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
            .filter(DanhSachYeuThich.id_user == user_id)
            .order_by(DanhSachYeuThich.created_at.desc(), SuKien.id.desc())
            .limit(limit)
            .all()
        )
    except SQLAlchemyError:
        logger.exception("Lỗi đọc danh_sach_yeu_thich cho user %s", user_id)
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Không thể tải danh sách yêu thích",
        )

    bookmarks = []
    for r in rows:
        item = serialize_event_card(r)
        item["id_sukien"] = r.id
        item["saved_at"] = r.created_at
        bookmarks.append(item)

    return {
        "user_id": str(user_id),
        "total_bookmarks": len(bookmarks),
        "bookmarks": bookmarks,
    }


# 4. API TỔNG HỢP TRANG CHỦ (1 REQUEST DUY NHẤT CHO TOÀN BỘ HOME SCREEN)
@router.get("/api/v1/home/feed", tags=["Home Feed"])
def get_home_feed(
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp Bearer token nếu truyền"),
    month: Optional[int] = Query(None, ge=1, le=12, description="Tùy chọn tháng (1-12) để test Ngày này năm xưa"),
    day: Optional[int] = Query(None, ge=1, le=31, description="Tùy chọn ngày (1-31) để test Ngày này năm xưa"),
    continue_limit: int = Query(5, ge=1, le=20),
    featured_limit: int = Query(5, ge=1, le=20),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Gom toàn bộ dữ liệu Trang chủ trong 1 request: Thống kê thật, Ngày này năm xưa, Mini Quiz, Tiếp tục đọc, Nổi bật và 24 Thời kỳ."""
    effective_user_id = resolve_optional_user_id(current_user, user_id)

    now_vn = datetime.now(VN_TZ)
    target_month = month if month is not None else now_vn.month
    target_day = day if day is not None else now_vn.day

    # Kiểm tra ngày hợp lệ theo lịch dương (cho phép 29/2 vì là ngày lịch sử năm nhuận)
    max_day_in_month = calendar.monthrange(2024, target_month)[1]
    if target_day > max_day_in_month:
        raise HTTPException(
            status_code=400,
            detail=f"Ngày không hợp lệ: tháng {target_month} chỉ có tối đa {max_day_in_month} ngày",
        )

    # 1. Tổng quan 24 thời kỳ + số lượng sự kiện từ cache dùng chung (0 query khi cache hit)
    overview_eras = get_cached_overview_base(db)
    total_events_count = sum(e["so_su_kien"] for e in overview_eras)

    thumb_sub = get_thumbnail_subquery(db)

    # 2. Thống kê thật của người dùng (gộp đếm bằng 1 query SQL, cô lập lỗi DB 2)
    read_events_count = 0
    in_progress_events_count = 0
    bookmarks_count = 0
    completed_by_era: dict[int, int] = {}
    continue_reading = []
    ready_for_quiz = []
    quiz_attempts_count = 0
    avg_quiz_score = 0.0

    if effective_user_id is not None:
        counts_row = (
            db.query(
                func.coalesce(func.sum(case((TienTrinhDoc.da_hoan_thanh == True, 1), else_=0)), 0),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    TienTrinhDoc.da_hoan_thanh == False,
                                    TienTrinhDoc.phan_tram_hoan_thanh > 0.0,
                                    TienTrinhDoc.phan_tram_hoan_thanh < 100.0,
                                ),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
            )
            .filter(TienTrinhDoc.id_user == effective_user_id)
            .first()
        )
        if counts_row:
            read_events_count = int(counts_row[0] or 0)
            in_progress_events_count = int(counts_row[1] or 0)

        completed_by_era = dict(
            db.query(SuKien.id_giai_doan, func.count(TienTrinhDoc.id))
            .join(SuKien, TienTrinhDoc.id_sukien == SuKien.id)
            .filter(TienTrinhDoc.id_user == effective_user_id, TienTrinhDoc.da_hoan_thanh == True)
            .group_by(SuKien.id_giai_doan)
            .all()
        )
        try:
            bookmarks_count = (
                db.query(func.count(DanhSachYeuThich.id_sukien))
                .filter(DanhSachYeuThich.id_user == effective_user_id)
                .scalar()
                or 0
            )
        except SQLAlchemyError:
            logger.warning("Lỗi đếm bookmark cho user %s", effective_user_id, exc_info=True)
            db.rollback()
            bookmarks_count = 0

        # Chỉ đẩy vào "Tiếp tục đọc" các bài thực sự đang đọc dở (0% < tiến độ < 100%)
        in_prog_rows = (
            db.query(
                TienTrinhDoc.id_sukien,
                SuKien.ten_sukien,
                SuKien.nam_dien_ra,
                SuKien.id_giai_doan,
                GiaiDoanLichSu.ten_giai_doan,
                GiaiDoanLichSu.loai_hinh,
                TienTrinhDoc.toa_do_scroll,
                TienTrinhDoc.phan_tram_hoan_thanh,
                TienTrinhDoc.last_read_at,
                thumb_sub.c.thumbnail_url,
            )
            .join(SuKien, TienTrinhDoc.id_sukien == SuKien.id)
            .outerjoin(GiaiDoanLichSu, SuKien.id_giai_doan == GiaiDoanLichSu.id)
            .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
            .filter(
                TienTrinhDoc.id_user == effective_user_id,
                TienTrinhDoc.da_hoan_thanh == False,
                TienTrinhDoc.phan_tram_hoan_thanh > 0.0,
                TienTrinhDoc.phan_tram_hoan_thanh < 100.0,
            )
            .order_by(TienTrinhDoc.last_read_at.desc(), TienTrinhDoc.id.desc())
            .limit(continue_limit)
            .all()
        )
        continue_reading = [
            {
                "id": r.id_sukien,
                "id_sukien": r.id_sukien,
                "ten_sukien": r.ten_sukien,
                "nam_dien_ra": r.nam_dien_ra,
                "id_giai_doan": r.id_giai_doan,
                "ten_giai_doan": r.ten_giai_doan,
                "loai_hinh": r.loai_hinh,
                "toa_do_scroll": r.toa_do_scroll,
                "phan_tram_hoan_thanh": r.phan_tram_hoan_thanh,
                "last_read_at": r.last_read_at,
                "thumbnail_url": r.thumbnail_url,
            }
            for r in in_prog_rows
        ]

        # Các bài đã đọc xong 100% -> gợi ý mở khóa Quiz củng cố
        done_rows = (
            db.query(
                TienTrinhDoc.id_sukien,
                SuKien.ten_sukien,
                SuKien.nam_dien_ra,
                SuKien.id_giai_doan,
                GiaiDoanLichSu.ten_giai_doan,
                GiaiDoanLichSu.loai_hinh,
                TienTrinhDoc.last_read_at,
                thumb_sub.c.thumbnail_url,
            )
            .join(SuKien, TienTrinhDoc.id_sukien == SuKien.id)
            .outerjoin(GiaiDoanLichSu, SuKien.id_giai_doan == GiaiDoanLichSu.id)
            .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
            .filter(TienTrinhDoc.id_user == effective_user_id, TienTrinhDoc.da_hoan_thanh == True)
            .order_by(TienTrinhDoc.last_read_at.desc(), TienTrinhDoc.id.desc())
            .limit(continue_limit)
            .all()
        )
        ready_for_quiz = [
            {
                "id": r.id_sukien,
                "id_sukien": r.id_sukien,
                "ten_sukien": r.ten_sukien,
                "nam_dien_ra": r.nam_dien_ra,
                "id_giai_doan": r.id_giai_doan,
                "ten_giai_doan": r.ten_giai_doan,
                "loai_hinh": r.loai_hinh,
                "quiz_unlocked": True,
                "last_read_at": r.last_read_at,
                "thumbnail_url": r.thumbnail_url,
            }
            for r in done_rows
        ]

        # Thống kê kết quả Quiz từ DB 2 (cô lập lỗi nếu DB 2 tạm trục trặc)
        try:
            quiz_agg = (
                quiz_db.query(
                    func.count(KetQuaQuiz.id),
                    func.avg(KetQuaQuiz.phan_tram_dung),
                )
                .filter(KetQuaQuiz.id_user == effective_user_id)
                .first()
            )
            if quiz_agg:
                quiz_attempts_count = quiz_agg[0] or 0
                avg_quiz_score = round(float(quiz_agg[1]), 2) if quiz_agg[1] is not None else 0.0
        except SQLAlchemyError:
            logger.warning("Lỗi đọc thống kê quiz từ DB 2 cho user %s", effective_user_id, exc_info=True)
            quiz_db.rollback()

    # 3. Ngày này năm xưa (On This Day — ưu tiên bài có ảnh và mốc lịch sử chuẩn <= 2020)
    on_this_day = None
    exact_candidates = (
        base_event_card_query(db, thumb_sub=thumb_sub)
        .filter(SuKien.thang_dien_ra == target_month, SuKien.ngay_dien_ra == target_day)
        .all()
    )
    if exact_candidates:
        best_otd = max(
            exact_candidates,
            key=lambda r: (
                1 if r.thumbnail_url else 0,
                1 if (r.nam_dien_ra is not None and r.nam_dien_ra <= 2020) else 0,
                len(r.noi_dung_tom_tat or ""),
                -r.id,
            ),
        )
        on_this_day = serialize_event_card(best_otd)
        on_this_day["match_type"] = "EXACT_DATE"
    else:
        month_candidates = (
            base_event_card_query(db, thumb_sub=thumb_sub)
            .filter(SuKien.thang_dien_ra == target_month)
            .all()
        )
        if month_candidates:
            best_otd = max(
                month_candidates,
                key=lambda r: (
                    1 if r.thumbnail_url else 0,
                    1 if (r.nam_dien_ra is not None and r.nam_dien_ra <= 2020) else 0,
                    -abs((r.ngay_dien_ra or target_day) - target_day),
                    len(r.noi_dung_tom_tat or ""),
                ),
            )
            on_this_day = serialize_event_card(best_otd)
            on_this_day["match_type"] = "SAME_MONTH"

    # 4. Mini Quiz 1 câu ngẫu nhiên từ DB 2
    mini_quiz = None
    try:
        q_row = quiz_db.query(CauHoiOnTap).order_by(func.random()).first()
        if q_row:
            mini_quiz = serialize_question(q_row)
    except SQLAlchemyError:
        logger.warning("Lỗi đọc mini_quiz từ DB 2", exc_info=True)
        quiz_db.rollback()

    # 5. Sự kiện tiêu biểu (đọc từ cache 15 phút thay vì aggregate LienKetSuKien mỗi request)
    featured_events = get_cached_featured_events(db, featured_limit)
    if on_this_day is None and featured_events:
        on_this_day = dict(featured_events[0])
        on_this_day["match_type"] = "FEATURED_FALLBACK"

    # 6. Danh sách 24 thời kỳ kèm tiến độ đọc
    eras_payload = []
    completed_eras_count = 0
    explored_eras_count = 0
    for era in overview_eras:
        total_in_era = era["so_su_kien"]
        done_in_era = completed_by_era.get(era["id"], 0)
        if done_in_era > 0:
            explored_eras_count += 1
        if total_in_era > 0 and done_in_era >= total_in_era:
            completed_eras_count += 1
        era_dict = serialize_era_brief(era)
        era_dict["so_su_kien"] = total_in_era
        era_dict["completed_events_count"] = done_in_era
        era_dict["progress_percent"] = (
            round((done_in_era / total_in_era) * 100, 1) if total_in_era > 0 else 0.0
        )
        eras_payload.append(era_dict)

    return {
        "date": {
            "day": target_day,
            "month": target_month,
            "label": f"{target_day} tháng {target_month}",
        },
        "stats": {
            "read_events_count": read_events_count,
            "in_progress_events_count": in_progress_events_count,
            "total_events_count": total_events_count,
            "completed_eras_count": completed_eras_count,
            "explored_eras_count": explored_eras_count,
            "total_eras_count": len(overview_eras),
            "bookmarks_count": bookmarks_count,
            "quiz_attempts_count": quiz_attempts_count,
            "avg_quiz_score": avg_quiz_score,
        },
        "on_this_day": on_this_day,
        "mini_quiz": mini_quiz,
        "continue_reading": continue_reading,
        "ready_for_quiz": ready_for_quiz,
        "featured_events": featured_events,
        "eras": eras_payload,
    }
