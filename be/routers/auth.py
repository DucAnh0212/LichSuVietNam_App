import logging
import uuid
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import and_, case, func, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth_utils import (
    assert_same_user,
    create_access_token,
    create_refresh_token,
    decode_token,
    get_current_user,
    get_optional_current_user,
    hash_password,
    is_jwt_enforced,
    resolve_actor_user_id,
    revoke_jti,
    verify_password,
)
from database_config import GiaiDoanLichSu, SuKien, TienTrinhDoc, User
from deps import PG_INT_MAX, PG_INT_MIN, check_rate_limit, get_db, get_thumbnail_subquery

logger = logging.getLogger(__name__)

router = APIRouter()


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    ho_ten: Optional[str] = Field(None, max_length=100)

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Tên đăng nhập phải có ít nhất 3 ký tự")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()

    @field_validator("ho_ten")
    @classmethod
    def clean_ho_ten(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def strip_username(cls, v: str) -> str:
        return v.strip()


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10, max_length=4096)


class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = Field(None, max_length=4096)


class ProgressUpdateRequest(BaseModel):
    id_user: Optional[uuid.UUID] = None
    id_sukien: int = Field(..., ge=PG_INT_MIN, le=PG_INT_MAX)
    toa_do_scroll: int = Field(..., ge=0, le=PG_INT_MAX)
    phan_tram_hoan_thanh: float = Field(..., ge=0.0, le=100.0)
    da_hoan_thanh: bool


def _build_session_payload(user: User, message: Optional[str] = None) -> dict:
    access_token, access_ttl = create_access_token(user.id, role=user.role or "USER")
    refresh_token, refresh_ttl = create_refresh_token(user.id)
    payload = {
        "user_id": str(user.id),
        "username": user.username,
        "email": user.email,
        "ho_ten": user.ho_ten,
        "role": user.role,
        "token_type": "bearer",
        "access_token": access_token,
        "expires_in": access_ttl,
        "refresh_token": refresh_token,
        "refresh_expires_in": refresh_ttl,
    }
    if message:
        payload["message"] = message
    return payload


@router.post("/api/v1/auth/register", status_code=status.HTTP_201_CREATED, tags=["Auth"])
def register(req: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(request, "auth_register", max_calls=10, window_sec=60)
    if db.query(User).filter(
        (func.lower(User.username) == req.username.lower()) | (func.lower(User.email) == req.email)
    ).first():
        raise HTTPException(status_code=400, detail="Tên đăng nhập hoặc email đã tồn tại")

    new_user = User(
        username=req.username,
        email=req.email,
        password_hash=hash_password(req.password),
        ho_ten=req.ho_ten,
        role="USER",
    )
    db.add(new_user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Tên đăng nhập hoặc email đã tồn tại")
    db.refresh(new_user)
    return _build_session_payload(new_user, message="Đăng ký thành công")


@router.post("/api/v1/auth/login", tags=["Auth"])
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)):
    check_rate_limit(request, "auth_login", max_calls=15, window_sec=60)
    user = db.query(User).filter(func.lower(User.username) == req.username.lower()).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sai tài khoản hoặc mật khẩu")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tài khoản này hiện đang bị khóa")

    return _build_session_payload(user, message="Đăng nhập thành công")


@router.post("/api/v1/auth/refresh", tags=["Auth"])
def refresh_session(req: RefreshTokenRequest, request: Request, db: Session = Depends(get_db)):
    """Đổi refresh token hợp lệ lấy cặp access/refresh token mới (xoay vòng token cũ)."""
    check_rate_limit(request, "auth_refresh", max_calls=20, window_sec=60)
    payload = decode_token(req.refresh_token, expected_type="refresh")
    user_id = uuid.UUID(payload["sub"])
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tài khoản không tồn tại")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tài khoản này hiện đang bị khóa")

    # Thu hồi refresh token cũ ngay sau khi sử dụng (chống replay)
    revoke_jti(payload["jti"], payload["exp"])
    return _build_session_payload(user, message="Làm mới phiên đăng nhập thành công")


@router.post("/api/v1/auth/logout", tags=["Auth"])
def logout(
    request: Request,
    req: Optional[LogoutRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
):
    """Đăng xuất và thu hồi access token hiện tại (kèm refresh token nếu client gửi lên)."""
    auth_header = request.headers.get("authorization", "")
    parts = auth_header.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        access_payload = decode_token(parts[1], expected_type="access")
        revoke_jti(access_payload["jti"], access_payload["exp"])

    if req and req.refresh_token:
        try:
            ref_payload = decode_token(req.refresh_token, expected_type="refresh")
            if ref_payload.get("sub") == str(current_user.id):
                revoke_jti(ref_payload["jti"], ref_payload["exp"])
        except HTTPException:
            # Refresh token đã hết hạn hoặc không hợp lệ -> bỏ qua khi đăng xuất
            pass

    return {"message": "Đăng xuất thành công"}


@router.get("/api/v1/auth/me", tags=["Auth"])
def get_current_session(current_user: User = Depends(get_current_user)):
    """Kiểm tra phiên hiện tại bằng Bearer token (thay thế tra cứu theo user_id không xác thực)."""
    return {
        "valid": True,
        "user_id": str(current_user.id),
        "username": current_user.username,
        "email": current_user.email,
        "ho_ten": current_user.ho_ten,
        "role": current_user.role,
    }


@router.get("/api/v1/auth/session/{user_id}", tags=["Auth"])
def verify_saved_session(
    user_id: uuid.UUID,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    """Kiểm tra phiên đăng nhập: bắt buộc Bearer khi AUTH_ENFORCE_JWT=1; tương thích ngược client cũ khi =0."""
    if current_user is not None:
        assert_same_user(current_user, user_id)
        target_user = current_user
    else:
        if is_jwt_enforced():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Vui lòng đăng nhập (thiếu header Authorization: Bearer <token>)",
                headers={"WWW-Authenticate": "Bearer"},
            )
        target_user = db.query(User).filter(User.id == user_id).first()
        if not target_user or not target_user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Phiên đăng nhập không hợp lệ hoặc tài khoản đã bị khóa",
            )
    return {
        "valid": True,
        "user_id": str(target_user.id),
        "username": target_user.username,
        "email": target_user.email,
        "ho_ten": target_user.ho_ten,
        "role": target_user.role,
    }


@router.post("/api/v1/reading-progress", tags=["Reading Progress"])
def save_reading_progress(
    req: ProgressUpdateRequest,
    request: Request,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    check_rate_limit(request, "reading_progress_write", max_calls=60, window_sec=60)
    user_id = resolve_actor_user_id(current_user, req.id_user, require_db_user=db)

    if not db.query(SuKien.id).filter(SuKien.id == req.id_sukien).first():
        raise HTTPException(status_code=404, detail="Không tìm thấy sự kiện")

    effective_done = bool(req.da_hoan_thanh or req.phan_tram_hoan_thanh >= 100.0)
    dialect_name = db.get_bind().dialect.name

    try:
        if dialect_name == "postgresql":
            stmt = pg_insert(TienTrinhDoc).values(
                id_user=user_id,
                id_sukien=req.id_sukien,
                toa_do_scroll=req.toa_do_scroll,
                phan_tram_hoan_thanh=req.phan_tram_hoan_thanh,
                da_hoan_thanh=effective_done,
            ).on_conflict_do_update(
                index_elements=["id_user", "id_sukien"],
                set_={
                    "toa_do_scroll": req.toa_do_scroll,
                    "phan_tram_hoan_thanh": req.phan_tram_hoan_thanh,
                    # Giữ trạng thái đã hoàn thành để việc đọc lại bài cũ không khóa lại Quiz
                    "da_hoan_thanh": or_(TienTrinhDoc.da_hoan_thanh, effective_done),
                    "last_read_at": func.now(),
                },
            )
            db.execute(stmt)
            db.commit()
            saved = (
                db.query(TienTrinhDoc.da_hoan_thanh)
                .filter(TienTrinhDoc.id_user == user_id, TienTrinhDoc.id_sukien == req.id_sukien)
                .first()
            )
            final_done = bool(saved.da_hoan_thanh) if saved else effective_done
        else:
            existing = (
                db.query(TienTrinhDoc)
                .filter(TienTrinhDoc.id_user == user_id, TienTrinhDoc.id_sukien == req.id_sukien)
                .first()
            )
            if existing:
                existing.toa_do_scroll = req.toa_do_scroll
                existing.phan_tram_hoan_thanh = req.phan_tram_hoan_thanh
                existing.da_hoan_thanh = bool(existing.da_hoan_thanh or effective_done)
                existing.last_read_at = func.now()
                final_done = existing.da_hoan_thanh
            else:
                row = TienTrinhDoc(
                    id_user=user_id,
                    id_sukien=req.id_sukien,
                    toa_do_scroll=req.toa_do_scroll,
                    phan_tram_hoan_thanh=req.phan_tram_hoan_thanh,
                    da_hoan_thanh=effective_done,
                )
                db.add(row)
                final_done = effective_done
            db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Dữ liệu tiến trình đọc không hợp lệ hoặc vi phạm ràng buộc dữ liệu",
        )

    return {
        "message": "Cập nhật tiến trình đọc thành công",
        "id_user": str(user_id),
        "id_sukien": req.id_sukien,
        "da_hoan_thanh": final_done,
        "quiz_unlocked": final_done,
    }


@router.get("/api/v1/reading-progress/{user_id}/summary", tags=["Reading Progress"])
def get_user_reading_summary(
    user_id: uuid.UUID,
    limit: int = Query(10, ge=1, le=50, description="Số bài vừa đọc gần đây muốn hiển thị"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    user_id = resolve_actor_user_id(current_user, user_id, require_db_user=db)

    total_system_events = db.query(func.count(SuKien.id)).scalar() or 0

    # Dùng 1 câu SQL tổng hợp duy nhất, thống nhất công thức đang đọc (0% < pct < 100%) với Home Feed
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
        .filter(TienTrinhDoc.id_user == user_id)
        .first()
    )
    completed_count = int(counts_row[0] or 0) if counts_row else 0
    in_progress_count = int(counts_row[1] or 0) if counts_row else 0

    thumb_sub = get_thumbnail_subquery(db)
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
        .order_by(TienTrinhDoc.last_read_at.desc(), TienTrinhDoc.id.desc())
        .limit(limit)
        .all()
    )

    recent_list = [
        {
            "id_sukien": r.id_sukien,
            "ten_sukien": r.ten_sukien,
            "nam_dien_ra": r.nam_dien_ra,
            "ten_giai_doan": r.ten_giai_doan,
            "toa_do_scroll": r.toa_do_scroll,
            "phan_tram_hoan_thanh": r.phan_tram_hoan_thanh,
            "da_hoan_thanh": r.da_hoan_thanh,
            "quiz_unlocked": r.da_hoan_thanh,  # Cờ báo cho Tùng biết sự kiện này đã đủ điều kiện mở câu hỏi ôn tập chưa
            "last_read_at": r.last_read_at,
            "thumbnail_url": r.thumbnail_url,
        }
        for r in recent_rows
    ]

    return {
        "user_id": str(user_id),
        "total_system_events": total_system_events,
        "completed_events": completed_count,
        "in_progress_events": in_progress_count,
        "completion_percentage": round((completed_count / total_system_events) * 100, 2) if total_system_events else 0.0,
        "last_active_event": recent_list[0] if recent_list else None,  # Sự kiện vừa đọc gần nhất để khôi phục nhanh
        "recent_history": recent_list,
    }


@router.get("/api/v1/reading-progress/{user_id}/{event_id}", tags=["Reading Progress"])
def get_reading_progress(
    user_id: uuid.UUID,
    event_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    user_id = resolve_actor_user_id(current_user, user_id)

    progress = (
        db.query(TienTrinhDoc)
        .filter(TienTrinhDoc.id_user == user_id, TienTrinhDoc.id_sukien == event_id)
        .first()
    )
    if not progress:
        return {
            "id_sukien": event_id,
            "toa_do_scroll": 0,
            "phan_tram_hoan_thanh": 0.0,
            "da_hoan_thanh": False,
            "quiz_unlocked": False,
            "last_read_at": None,
        }
    return {
        "id_sukien": progress.id_sukien,
        "toa_do_scroll": progress.toa_do_scroll,
        "phan_tram_hoan_thanh": progress.phan_tram_hoan_thanh,
        "da_hoan_thanh": progress.da_hoan_thanh,
        "quiz_unlocked": progress.da_hoan_thanh,
        "last_read_at": progress.last_read_at,
    }
