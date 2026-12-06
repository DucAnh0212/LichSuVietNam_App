import uuid
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database_config import (
    DanhSachYeuThich,
    GiaiDoanLichSu,
    SuKien,
    TienTrinhDoc,
    get_thumbnail_subquery,
)
from routers.quiz_comments import (
    PG_INT_MAX,
    PG_INT_MIN,
    _apply_rate_limit,
    get_db,
    get_quiz_db,
)

router = APIRouter()


class BookmarkRequest(BaseModel):
    id_user: uuid.UUID
    id_sukien: int = Field(..., ge=PG_INT_MIN, le=PG_INT_MAX)


def _ensure_event_exists(db: Session, event_id: int) -> None:
    """Đảm bảo sự kiện tồn tại trong CSDL chính trước khi thao tác bookmark."""
    if not db.query(SuKien.id).filter(SuKien.id == event_id).first():
        raise HTTPException(status_code=404, detail="Không tìm thấy sự kiện")


def _load_event_metadata_map(db: Session, event_ids: List[int]) -> Dict[int, dict]:
    """Lấy thông tin tóm tắt + giai đoạn + thumbnail cho tập event_ids."""
    if not event_ids:
        return {}

    thumb_sub = get_thumbnail_subquery(db)
    rows = (
        db.query(
            SuKien.id,
            SuKien.id_giai_doan,
            GiaiDoanLichSu.ten_giai_doan,
            SuKien.ten_sukien,
            SuKien.nam_dien_ra,
            SuKien.thang_dien_ra,
            SuKien.ngay_dien_ra,
            SuKien.noi_dung_tom_tat,
            thumb_sub.c.thumbnail_url,
        )
        .outerjoin(GiaiDoanLichSu, SuKien.id_giai_doan == GiaiDoanLichSu.id)
        .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
        .filter(SuKien.id.in_(event_ids))
        .all()
    )
    return {
        r.id: {
            "id": r.id,
            "id_giai_doan": r.id_giai_doan,
            "ten_giai_doan": r.ten_giai_doan,
            "ten_sukien": r.ten_sukien,
            "nam_dien_ra": r.nam_dien_ra,
            "thang_dien_ra": r.thang_dien_ra,
            "ngay_dien_ra": r.ngay_dien_ra,
            "noi_dung_tom_tat": r.noi_dung_tom_tat,
            "thumbnail_url": r.thumbnail_url,
        }
        for r in rows
    }


def _build_bookmark_items(
    db: Session,
    bookmark_rows: List[DanhSachYeuThich],
    era_id: Optional[int] = None,
) -> List[dict]:
    """Gắn thông tin sự kiện vào danh sách bản ghi bookmark theo đúng thứ tự."""
    if not bookmark_rows:
        return []

    event_map = _load_event_metadata_map(db, [b.id_sukien for b in bookmark_rows])
    items = []
    for row in bookmark_rows:
        ev = event_map.get(row.id_sukien)
        if not ev:
            continue
        if era_id is not None and ev["id_giai_doan"] != era_id:
            continue
        items.append(
            {
                "id": row.id,
                "id_user": str(row.id_user),
                "id_sukien": row.id_sukien,
                "created_at": row.created_at,
                "is_bookmarked": True,
                "id_giai_doan": ev["id_giai_doan"],
                "ten_giai_doan": ev["ten_giai_doan"],
                "ten_sukien": ev["ten_sukien"],
                "nam_dien_ra": ev["nam_dien_ra"],
                "thang_dien_ra": ev["thang_dien_ra"],
                "ngay_dien_ra": ev["ngay_dien_ra"],
                "noi_dung_tom_tat": ev["noi_dung_tom_tat"],
                "thumbnail_url": ev["thumbnail_url"],
            }
        )
    return items


@router.post("/api/v1/bookmarks/toggle", tags=["Bookmarks (Yêu thích)"])
def toggle_bookmark(
    req: BookmarkRequest,
    request: Request,
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Bật hoặc tắt trạng thái yêu thích (bookmark) của người dùng cho một sự kiện."""
    _apply_rate_limit(request, "bookmarks_toggle", max_calls=60, window_sec=60)
    _ensure_event_exists(db, req.id_sukien)

    existing = (
        quiz_db.query(DanhSachYeuThich)
        .filter(
            DanhSachYeuThich.id_user == req.id_user,
            DanhSachYeuThich.id_sukien == req.id_sukien,
        )
        .first()
    )
    if existing:
        quiz_db.delete(existing)
        quiz_db.commit()
        return {
            "message": "Đã bỏ khỏi danh sách yêu thích",
            "id_user": str(req.id_user),
            "id_sukien": req.id_sukien,
            "is_bookmarked": False,
            "created_at": None,
        }

    bookmark = DanhSachYeuThich(id_user=req.id_user, id_sukien=req.id_sukien)
    quiz_db.add(bookmark)
    try:
        quiz_db.commit()
    except IntegrityError:
        quiz_db.rollback()
        bookmark = (
            quiz_db.query(DanhSachYeuThich)
            .filter(
                DanhSachYeuThich.id_user == req.id_user,
                DanhSachYeuThich.id_sukien == req.id_sukien,
            )
            .first()
        )
        return {
            "message": "Sự kiện đã nằm trong danh sách yêu thích",
            "id_user": str(req.id_user),
            "id_sukien": req.id_sukien,
            "is_bookmarked": True,
            "created_at": bookmark.created_at if bookmark else None,
        }

    quiz_db.refresh(bookmark)
    return {
        "message": "Đã thêm vào danh sách yêu thích",
        "id_user": str(req.id_user),
        "id_sukien": req.id_sukien,
        "is_bookmarked": True,
        "created_at": bookmark.created_at,
    }


@router.post("/api/v1/bookmarks", status_code=status.HTTP_201_CREATED, tags=["Bookmarks (Yêu thích)"])
def add_bookmark(
    req: BookmarkRequest,
    request: Request,
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Thêm sự kiện vào danh sách yêu thích (idempotent, an toàn khi đồng bộ offline lên server)."""
    _apply_rate_limit(request, "bookmarks_add", max_calls=60, window_sec=60)
    _ensure_event_exists(db, req.id_sukien)

    existing = (
        quiz_db.query(DanhSachYeuThich)
        .filter(
            DanhSachYeuThich.id_user == req.id_user,
            DanhSachYeuThich.id_sukien == req.id_sukien,
        )
        .first()
    )
    if existing:
        return {
            "message": "Sự kiện đã có trong danh sách yêu thích",
            "id_user": str(req.id_user),
            "id_sukien": req.id_sukien,
            "is_bookmarked": True,
            "already_exists": True,
            "created_at": existing.created_at,
        }

    bookmark = DanhSachYeuThich(id_user=req.id_user, id_sukien=req.id_sukien)
    quiz_db.add(bookmark)
    try:
        quiz_db.commit()
    except IntegrityError:
        quiz_db.rollback()
        existing = (
            quiz_db.query(DanhSachYeuThich)
            .filter(
                DanhSachYeuThich.id_user == req.id_user,
                DanhSachYeuThich.id_sukien == req.id_sukien,
            )
            .first()
        )
        return {
            "message": "Sự kiện đã có trong danh sách yêu thích",
            "id_user": str(req.id_user),
            "id_sukien": req.id_sukien,
            "is_bookmarked": True,
            "already_exists": True,
            "created_at": existing.created_at if existing else None,
        }

    quiz_db.refresh(bookmark)
    return {
        "message": "Đã thêm vào danh sách yêu thích",
        "id_user": str(req.id_user),
        "id_sukien": req.id_sukien,
        "is_bookmarked": True,
        "already_exists": False,
        "created_at": bookmark.created_at,
    }


@router.delete("/api/v1/bookmarks/{user_id}/{event_id}", tags=["Bookmarks (Yêu thích)"])
def remove_bookmark(
    user_id: uuid.UUID,
    event_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Xóa sự kiện khỏi danh sách yêu thích của người dùng (idempotent)."""
    existing = (
        quiz_db.query(DanhSachYeuThich)
        .filter(
            DanhSachYeuThich.id_user == user_id,
            DanhSachYeuThich.id_sukien == event_id,
        )
        .first()
    )
    if not existing:
        return {
            "message": "Sự kiện không nằm trong danh sách yêu thích",
            "id_user": str(user_id),
            "id_sukien": event_id,
            "is_bookmarked": False,
            "deleted": False,
        }

    quiz_db.delete(existing)
    quiz_db.commit()
    return {
        "message": "Đã bỏ khỏi danh sách yêu thích",
        "id_user": str(user_id),
        "id_sukien": event_id,
        "is_bookmarked": False,
        "deleted": True,
    }


@router.get("/api/v1/bookmarks/{user_id}", tags=["Bookmarks (Yêu thích)"])
def get_user_bookmarks(
    user_id: uuid.UUID,
    page: int = Query(1, ge=1, le=10000, description="Trang hiện tại (bắt đầu từ 1)"),
    limit: int = Query(20, ge=1, le=100, description="Số sự kiện yêu thích mỗi trang"),
    era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc theo giai đoạn lịch sử"),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Lấy danh sách sự kiện yêu thích của người dùng kèm thông tin hiển thị cho Trang chủ."""
    all_rows = (
        quiz_db.query(DanhSachYeuThich)
        .filter(DanhSachYeuThich.id_user == user_id)
        .order_by(DanhSachYeuThich.created_at.desc(), DanhSachYeuThich.id.desc())
        .all()
    )

    all_items = _build_bookmark_items(db, all_rows, era_id=era_id)
    total_bookmarks = len(all_items)
    offset = (page - 1) * limit
    paged_items = all_items[offset : offset + limit]

    return {
        "user_id": str(user_id),
        "page": page,
        "limit": limit,
        "total_bookmarks": total_bookmarks,
        "has_more": (offset + len(paged_items)) < total_bookmarks,
        "bookmarked_event_ids": [item["id_sukien"] for item in all_items],
        "bookmarks": paged_items,
    }


@router.get("/api/v1/bookmarks/{user_id}/{event_id}", tags=["Bookmarks (Yêu thích)"])
def get_bookmark_status(
    user_id: uuid.UUID,
    event_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Kiểm tra nhanh một sự kiện có đang được người dùng đánh dấu yêu thích hay không."""
    row = (
        quiz_db.query(DanhSachYeuThich)
        .filter(
            DanhSachYeuThich.id_user == user_id,
            DanhSachYeuThich.id_sukien == event_id,
        )
        .first()
    )
    return {
        "id_user": str(user_id),
        "id_sukien": event_id,
        "is_bookmarked": row is not None,
        "created_at": row.created_at if row else None,
    }


def _build_home_feed(
    db: Session,
    quiz_db: Session,
    user_id: Optional[uuid.UUID],
    favorites_limit: int,
    recent_limit: int,
    milestones_limit: int,
) -> dict:
    """Tổng hợp dữ liệu Trang chủ cho cả chế độ khách và người dùng đã đăng nhập."""
    total_system_events = db.query(func.count(SuKien.id)).scalar() or 0

    eras = db.query(GiaiDoanLichSu).order_by(GiaiDoanLichSu.nam_bat_dau.asc()).all()
    era_counts = dict(
        db.query(SuKien.id_giai_doan, func.count(SuKien.id))
        .group_by(SuKien.id_giai_doan)
        .all()
    )
    featured_eras = [
        {
            "id": era.id,
            "ten_giai_doan": era.ten_giai_doan,
            "nam_bat_dau": era.nam_bat_dau,
            "nam_ket_thuc": era.nam_ket_thuc,
            "mo_ta": era.mo_ta_ngan,
            "so_su_kien": era_counts.get(era.id, 0),
        }
        for era in eras
    ]

    favorite_rows: List[DanhSachYeuThich] = []
    if user_id is not None:
        favorite_rows = (
            quiz_db.query(DanhSachYeuThich)
            .filter(DanhSachYeuThich.id_user == user_id)
            .order_by(DanhSachYeuThich.created_at.desc(), DanhSachYeuThich.id.desc())
            .all()
        )
    bookmarked_ids = [row.id_sukien for row in favorite_rows]
    bookmarked_set = set(bookmarked_ids)
    favorite_items = _build_bookmark_items(db, favorite_rows[:favorites_limit])

    thumb_sub = get_thumbnail_subquery(db)
    milestone_rows = (
        db.query(
            SuKien.id,
            SuKien.id_giai_doan,
            GiaiDoanLichSu.ten_giai_doan,
            SuKien.ten_sukien,
            SuKien.nam_dien_ra,
            SuKien.thang_dien_ra,
            SuKien.ngay_dien_ra,
            SuKien.noi_dung_tom_tat,
            thumb_sub.c.thumbnail_url,
        )
        .outerjoin(GiaiDoanLichSu, SuKien.id_giai_doan == GiaiDoanLichSu.id)
        .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
        .order_by(thumb_sub.c.thumbnail_url.is_(None).asc(), SuKien.nam_dien_ra.asc(), SuKien.id.asc())
        .limit(milestones_limit)
        .all()
    )
    milestone_events = [
        {
            "id": r.id,
            "id_giai_doan": r.id_giai_doan,
            "ten_giai_doan": r.ten_giai_doan,
            "ten_sukien": r.ten_sukien,
            "nam_dien_ra": r.nam_dien_ra,
            "thang_dien_ra": r.thang_dien_ra,
            "ngay_dien_ra": r.ngay_dien_ra,
            "noi_dung_tom_tat": r.noi_dung_tom_tat,
            "thumbnail_url": r.thumbnail_url,
            "is_bookmarked": r.id in bookmarked_set,
        }
        for r in milestone_rows
    ]

    completed_count = 0
    in_progress_count = 0
    recent_history = []
    if user_id is not None:
        completed_count = (
            db.query(func.count(TienTrinhDoc.id))
            .filter(TienTrinhDoc.id_user == user_id, TienTrinhDoc.da_hoan_thanh == True)
            .scalar()
            or 0
        )
        in_progress_count = (
            db.query(func.count(TienTrinhDoc.id))
            .filter(TienTrinhDoc.id_user == user_id, TienTrinhDoc.da_hoan_thanh == False)
            .scalar()
            or 0
        )
        recent_rows = (
            db.query(
                TienTrinhDoc.id_sukien,
                SuKien.ten_sukien,
                SuKien.nam_dien_ra,
                GiaiDoanLichSu.ten_giai_doan,
                TienTrinhDoc.toa_do_scroll,
                TienTrinhDoc.phan_tram_hoan_thanh,
                TienTrinhDoc.da_hoan_thanh,
                TienTrinhDoc.last_read_at,
                thumb_sub.c.thumbnail_url,
            )
            .join(SuKien, TienTrinhDoc.id_sukien == SuKien.id)
            .outerjoin(GiaiDoanLichSu, SuKien.id_giai_doan == GiaiDoanLichSu.id)
            .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
            .filter(TienTrinhDoc.id_user == user_id)
            .order_by(TienTrinhDoc.last_read_at.desc())
            .limit(recent_limit)
            .all()
        )
        recent_history = [
            {
                "id_sukien": r.id_sukien,
                "ten_sukien": r.ten_sukien,
                "nam_dien_ra": r.nam_dien_ra,
                "ten_giai_doan": r.ten_giai_doan,
                "toa_do_scroll": r.toa_do_scroll,
                "phan_tram_hoan_thanh": r.phan_tram_hoan_thanh,
                "da_hoan_thanh": r.da_hoan_thanh,
                "quiz_unlocked": r.da_hoan_thanh,
                "is_bookmarked": r.id_sukien in bookmarked_set,
                "last_read_at": r.last_read_at,
                "thumbnail_url": r.thumbnail_url,
            }
            for r in recent_rows
        ]

    return {
        "user_id": str(user_id) if user_id is not None else None,
        "reading_summary": {
            "total_system_events": total_system_events,
            "completed_events": completed_count,
            "in_progress_events": in_progress_count,
            "completion_percentage": round((completed_count / total_system_events) * 100, 2)
            if total_system_events
            else 0.0,
            "last_active_event": recent_history[0] if recent_history else None,
            "recent_history": recent_history,
        },
        "featured_eras": featured_eras,
        "milestone_events": milestone_events,
        "favorites": {
            "total_bookmarks": len(bookmarked_ids),
            "bookmarked_event_ids": bookmarked_ids,
            "items": favorite_items,
        },
    }


@router.get("/api/v1/home", tags=["Home (Trang chủ)"])
def get_home_feed(
    user_id: Optional[uuid.UUID] = Query(None, description="ID người dùng (bỏ trống nếu xem ở chế độ khách)"),
    favorites_limit: int = Query(10, ge=1, le=50, description="Số sự kiện yêu thích tối đa trả về"),
    recent_limit: int = Query(5, ge=1, le=20, description="Số bài đang đọc gần đây"),
    milestones_limit: int = Query(10, ge=1, le=30, description="Số cột mốc nổi bật trên trang chủ"),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """API tổng hợp dữ liệu cho Trang chủ (hỗ trợ cả khách và người dùng)."""
    return _build_home_feed(db, quiz_db, user_id, favorites_limit, recent_limit, milestones_limit)


@router.get("/api/v1/home/{user_id}", tags=["Home (Trang chủ)"])
def get_user_home_feed(
    user_id: uuid.UUID,
    favorites_limit: int = Query(10, ge=1, le=50, description="Số sự kiện yêu thích tối đa trả về"),
    recent_limit: int = Query(5, ge=1, le=20, description="Số bài đang đọc gần đây"),
    milestones_limit: int = Query(10, ge=1, le=30, description="Số cột mốc nổi bật trên trang chủ"),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """API tổng hợp dữ liệu Trang chủ theo đường dẫn user_id."""
    return _build_home_feed(db, quiz_db, user_id, favorites_limit, recent_limit, milestones_limit)
