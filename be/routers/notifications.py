import logging
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from auth_utils import get_optional_current_user, resolve_actor_user_id
from database_config import ThongBao, User
from deps import PG_BIGINT_MAX, check_rate_limit, format_relative_time_vi, get_quiz_db

logger = logging.getLogger(__name__)

router = APIRouter()


def serialize_notification(n: ThongBao) -> dict:
    """Chuyển bản ghi thông báo thành payload gọn gồm display_text và target điều hướng cho FE Android."""
    return {
        "id": n.id,
        "display_text": f"{n.ten_nguoi_gui}-{n.noi_dung_binh_luan}",
        "is_read": bool(n.da_doc),
        "created_at": n.created_at,
        "thoi_gian_hien_thi": format_relative_time_vi(n.created_at),
        "target": {
            "event_id": n.id_sukien,
            "parent_comment_id": n.id_binh_luan_goc,
            "comment_id": n.id_binh_luan_reply,
        },
    }


def _fetch_notifications_for_user(
    actor_id: uuid.UUID,
    unread_only: bool,
    page: int,
    limit: int,
    quiz_db: Session,
) -> dict:
    try:
        base_q = quiz_db.query(ThongBao).filter(ThongBao.id_user_nhan == actor_id)
        unread_count = (
            quiz_db.query(func.count(ThongBao.id))
            .filter(ThongBao.id_user_nhan == actor_id, ThongBao.da_doc == False)
            .scalar()
            or 0
        )
        filtered_q = base_q.filter(ThongBao.da_doc == False) if unread_only else base_q
        total_notifications = filtered_q.count()
        offset = (page - 1) * limit
        rows = (
            filtered_q.order_by(ThongBao.created_at.desc(), ThongBao.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
    except SQLAlchemyError:
        logger.exception("Lỗi đọc danh sách thông báo cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Thông báo tạm thời không khả dụng")

    return {
        "user_id": str(actor_id),
        "page": page,
        "limit": limit,
        "unread_count": int(unread_count),
        "total_notifications": int(total_notifications),
        "has_more": (offset + len(rows)) < total_notifications,
        "notifications": [serialize_notification(r) for r in rows],
    }


@router.get("/api/v1/notifications", tags=["Notifications (Thông báo)"])
def get_my_notifications(
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp Bearer token nếu truyền"),
    unread_only: bool = Query(False, description="Chỉ lấy thông báo chưa đọc"),
    page: int = Query(1, ge=1, le=10000),
    limit: int = Query(20, ge=1, le=100),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    actor_id = resolve_actor_user_id(current_user, user_id)
    return _fetch_notifications_for_user(actor_id, unread_only, page, limit, quiz_db)


@router.get("/api/v1/notifications/{user_id}", tags=["Notifications (Thông báo)"])
def get_user_notifications(
    user_id: uuid.UUID,
    unread_only: bool = Query(False, description="Chỉ lấy thông báo chưa đọc"),
    page: int = Query(1, ge=1, le=10000),
    limit: int = Query(20, ge=1, le=100),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    actor_id = resolve_actor_user_id(current_user, user_id)
    return _fetch_notifications_for_user(actor_id, unread_only, page, limit, quiz_db)


@router.patch("/api/v1/notifications/{notification_id}/read", tags=["Notifications (Thông báo)"])
def mark_notification_read(
    request: Request,
    notification_id: int = Path(..., ge=1, le=PG_BIGINT_MAX),
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp Bearer token nếu truyền"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    check_rate_limit(request, "notifications_write", max_calls=60, window_sec=60)
    actor_id = resolve_actor_user_id(current_user, user_id)

    try:
        row = quiz_db.query(ThongBao).filter(ThongBao.id == notification_id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Không tìm thấy thông báo")
        if row.id_user_nhan != actor_id:
            raise HTTPException(status_code=403, detail="Bạn không có quyền thao tác trên thông báo này")
        if not row.da_doc:
            row.da_doc = True
            quiz_db.commit()
            quiz_db.refresh(row)
    except HTTPException:
        raise
    except SQLAlchemyError:
        logger.exception("Lỗi cập nhật trạng thái đọc thông báo %s", notification_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Thông báo tạm thời không khả dụng")

    return {
        "message": "Đã đánh dấu thông báo đã đọc",
        "notification": serialize_notification(row),
    }


@router.patch("/api/v1/notifications/{user_id}/read-all", tags=["Notifications (Thông báo)"])
def mark_all_notifications_read(
    user_id: uuid.UUID,
    request: Request,
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    check_rate_limit(request, "notifications_write", max_calls=60, window_sec=60)
    actor_id = resolve_actor_user_id(current_user, user_id)

    try:
        updated_count = (
            quiz_db.query(ThongBao)
            .filter(ThongBao.id_user_nhan == actor_id, ThongBao.da_doc == False)
            .update({ThongBao.da_doc: True}, synchronize_session=False)
        )
        quiz_db.commit()
    except SQLAlchemyError:
        logger.exception("Lỗi đánh dấu tất cả thông báo đã đọc cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Thông báo tạm thời không khả dụng")

    return {
        "message": "Đã đánh dấu tất cả thông báo là đã đọc",
        "user_id": str(actor_id),
        "updated_count": int(updated_count or 0),
    }

