import logging
import uuid
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from auth_utils import get_optional_current_user, resolve_actor_user_id
from database_config import (
    DanhSachYeuThich,
    GiaiDoanLichSu,
    SuKien,
    User,
    get_thumbnail_subquery,
)
from deps import (
    PG_INT_MAX,
    PG_INT_MIN,
    check_rate_limit,
    get_db,
    get_quiz_db,
)

logger = logging.getLogger(__name__)

router = APIRouter()


class BookmarkRequest(BaseModel):
    id_user: Optional[uuid.UUID] = None
    id_sukien: int = Field(..., ge=PG_INT_MIN, le=PG_INT_MAX)


def _ensure_event_exists(db: Session, event_id: int) -> None:
    """Đảm bảo sự kiện tồn tại trong CSDL chính trước khi thao tác bookmark."""
    try:
        exists = db.query(SuKien.id).filter(SuKien.id == event_id).first()
    except SQLAlchemyError:
        logger.exception("Lỗi kiểm tra sự kiện %s trên DB 1", event_id)
        db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu sự kiện tạm thời không khả dụng")
    if not exists:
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
        .filter(SuKien.id.in_(event_ids))
        .all()
    )
    return {
        r.id: {
            "id": r.id,
            "id_giai_doan": r.id_giai_doan,
            "ten_giai_doan": r.ten_giai_doan,
            "loai_hinh": r.loai_hinh,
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
                "saved_at": row.created_at,
                "is_bookmarked": True,
                "id_giai_doan": ev["id_giai_doan"],
                "ten_giai_doan": ev["ten_giai_doan"],
                "loai_hinh": ev["loai_hinh"],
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
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Bật hoặc tắt trạng thái yêu thích (bookmark) của người dùng cho một sự kiện."""
    check_rate_limit(request, "bookmarks_toggle", max_calls=60, window_sec=60)
    actor_id = resolve_actor_user_id(current_user, req.id_user)
    _ensure_event_exists(db, req.id_sukien)

    try:
        existing = (
            quiz_db.query(DanhSachYeuThich)
            .filter(
                DanhSachYeuThich.id_user == actor_id,
                DanhSachYeuThich.id_sukien == req.id_sukien,
            )
            .first()
        )
        if existing:
            quiz_db.delete(existing)
            quiz_db.commit()
            return {
                "message": "Đã bỏ khỏi danh sách yêu thích",
                "id_user": str(actor_id),
                "id_sukien": req.id_sukien,
                "is_bookmarked": False,
                "bookmarked": False,
                "created_at": None,
            }

        bookmark = DanhSachYeuThich(id_user=actor_id, id_sukien=req.id_sukien)
        quiz_db.add(bookmark)
        try:
            quiz_db.commit()
        except IntegrityError:
            quiz_db.rollback()
            bookmark = (
                quiz_db.query(DanhSachYeuThich)
                .filter(
                    DanhSachYeuThich.id_user == actor_id,
                    DanhSachYeuThich.id_sukien == req.id_sukien,
                )
                .first()
            )
            return {
                "message": "Sự kiện đã nằm trong danh sách yêu thích",
                "id_user": str(actor_id),
                "id_sukien": req.id_sukien,
                "is_bookmarked": True,
                "bookmarked": True,
                "created_at": bookmark.created_at if bookmark else None,
            }

        quiz_db.refresh(bookmark)
        return {
            "message": "Đã thêm vào danh sách yêu thích",
            "id_user": str(actor_id),
            "id_sukien": req.id_sukien,
            "is_bookmarked": True,
            "bookmarked": True,
            "created_at": bookmark.created_at,
        }
    except SQLAlchemyError:
        logger.exception("Lỗi cập nhật danh_sach_yeu_thich cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Yêu thích tạm thời không khả dụng")


@router.post("/api/v1/bookmarks", status_code=status.HTTP_201_CREATED, tags=["Bookmarks (Yêu thích)"])
def add_bookmark(
    req: BookmarkRequest,
    request: Request,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Thêm sự kiện vào danh sách yêu thích (idempotent, an toàn khi đồng bộ offline lên server)."""
    check_rate_limit(request, "bookmarks_add", max_calls=60, window_sec=60)
    actor_id = resolve_actor_user_id(current_user, req.id_user)
    _ensure_event_exists(db, req.id_sukien)

    try:
        existing = (
            quiz_db.query(DanhSachYeuThich)
            .filter(
                DanhSachYeuThich.id_user == actor_id,
                DanhSachYeuThich.id_sukien == req.id_sukien,
            )
            .first()
        )
        if existing:
            return {
                "message": "Sự kiện đã có trong danh sách yêu thích",
                "id_user": str(actor_id),
                "id_sukien": req.id_sukien,
                "is_bookmarked": True,
                "bookmarked": True,
                "already_exists": True,
                "created_at": existing.created_at,
            }

        bookmark = DanhSachYeuThich(id_user=actor_id, id_sukien=req.id_sukien)
        quiz_db.add(bookmark)
        try:
            quiz_db.commit()
        except IntegrityError:
            quiz_db.rollback()
            existing = (
                quiz_db.query(DanhSachYeuThich)
                .filter(
                    DanhSachYeuThich.id_user == actor_id,
                    DanhSachYeuThich.id_sukien == req.id_sukien,
                )
                .first()
            )
            return {
                "message": "Sự kiện đã có trong danh sách yêu thích",
                "id_user": str(actor_id),
                "id_sukien": req.id_sukien,
                "is_bookmarked": True,
                "bookmarked": True,
                "already_exists": True,
                "created_at": existing.created_at if existing else None,
            }

        quiz_db.refresh(bookmark)
        return {
            "message": "Đã thêm vào danh sách yêu thích",
            "id_user": str(actor_id),
            "id_sukien": req.id_sukien,
            "is_bookmarked": True,
            "bookmarked": True,
            "already_exists": False,
            "created_at": bookmark.created_at,
        }
    except SQLAlchemyError:
        logger.exception("Lỗi thêm danh_sach_yeu_thich cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Yêu thích tạm thời không khả dụng")


@router.delete("/api/v1/bookmarks/{user_id}/{event_id}", tags=["Bookmarks (Yêu thích)"])
def remove_bookmark(
    user_id: uuid.UUID,
    event_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Xóa sự kiện khỏi danh sách yêu thích của người dùng (idempotent)."""
    actor_id = resolve_actor_user_id(current_user, user_id)

    try:
        existing = (
            quiz_db.query(DanhSachYeuThich)
            .filter(
                DanhSachYeuThich.id_user == actor_id,
                DanhSachYeuThich.id_sukien == event_id,
            )
            .first()
        )
        if not existing:
            return {
                "message": "Sự kiện không nằm trong danh sách yêu thích",
                "id_user": str(actor_id),
                "id_sukien": event_id,
                "is_bookmarked": False,
                "bookmarked": False,
                "deleted": False,
            }

        quiz_db.delete(existing)
        quiz_db.commit()
    except SQLAlchemyError:
        logger.exception("Lỗi xóa danh_sach_yeu_thich cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Yêu thích tạm thời không khả dụng")

    return {
        "message": "Đã bỏ khỏi danh sách yêu thích",
        "id_user": str(actor_id),
        "id_sukien": event_id,
        "is_bookmarked": False,
        "bookmarked": False,
        "deleted": True,
    }


@router.get("/api/v1/bookmarks/{user_id}", tags=["Bookmarks (Yêu thích)"])
def get_user_bookmarks(
    user_id: uuid.UUID,
    page: int = Query(1, ge=1, le=10000, description="Trang hiện tại (bắt đầu từ 1)"),
    limit: int = Query(20, ge=1, le=100, description="Số sự kiện yêu thích mỗi trang"),
    era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc theo giai đoạn lịch sử"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Lấy danh sách sự kiện yêu thích của người dùng kèm thông tin hiển thị cho Trang chủ."""
    actor_id = resolve_actor_user_id(current_user, user_id)

    try:
        all_rows = (
            quiz_db.query(DanhSachYeuThich)
            .filter(DanhSachYeuThich.id_user == actor_id)
            .order_by(DanhSachYeuThich.created_at.desc(), DanhSachYeuThich.id.desc())
            .all()
        )
    except SQLAlchemyError:
        logger.exception("Lỗi đọc danh_sach_yeu_thich cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Yêu thích tạm thời không khả dụng")

    all_items = _build_bookmark_items(db, all_rows, era_id=era_id)
    total_bookmarks = len(all_items)
    offset = (page - 1) * limit
    paged_items = all_items[offset : offset + limit]

    return {
        "user_id": str(actor_id),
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
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Kiểm tra nhanh một sự kiện có đang được người dùng đánh dấu yêu thích hay không."""
    actor_id = resolve_actor_user_id(current_user, user_id)

    try:
        row = (
            quiz_db.query(DanhSachYeuThich)
            .filter(
                DanhSachYeuThich.id_user == actor_id,
                DanhSachYeuThich.id_sukien == event_id,
            )
            .first()
        )
    except SQLAlchemyError:
        logger.exception("Lỗi kiểm tra bookmark cho user %s event %s", actor_id, event_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Yêu thích tạm thời không khả dụng")

    return {
        "id_user": str(actor_id),
        "id_sukien": event_id,
        "is_bookmarked": row is not None,
        "bookmarked": row is not None,
        "created_at": row.created_at if row else None,
    }
