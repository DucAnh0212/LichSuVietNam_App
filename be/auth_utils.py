import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
import uuid
from typing import Optional

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from database_config import User
from deps import get_db

logger = logging.getLogger(__name__)

# Thời hạn mặc định cho phiên đăng nhập Mobile (cấu hình qua biến môi trường)
ACCESS_TOKEN_EXPIRE_SECONDS = int(os.getenv("JWT_ACCESS_EXPIRE_MINUTES", "1440")) * 60
REFRESH_TOKEN_EXPIRE_SECONDS = int(os.getenv("JWT_REFRESH_EXPIRE_DAYS", "30")) * 86400

_SECRET_LOCK = threading.Lock()
_EPHEMERAL_SECRET: Optional[bytes] = None

# Danh sách token đã thu hồi khi đăng xuất hoặc xoay refresh token (jti -> exp timestamp)
# shortcut: in-memory revocation map is per-process; move to Redis/DB when running multiple workers
_REVOKED_JTIS: dict[str, float] = {}
_REVOKED_MAX_ENTRIES = 10_000
_REVOKE_LOCK = threading.Lock()

_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    """Băm mật khẩu văn bản bằng thư viện bcrypt gốc (cost factor 12)."""
    # Giới hạn tối đa 72 bytes theo chuẩn thiết kế của thuật toán Bcrypt
    pwd_bytes = plain_password.encode("utf-8")[:72]
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(pwd_bytes, salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """So khớp mật khẩu người dùng nhập với chuỗi hash trong database."""
    pwd_bytes = plain_password.encode("utf-8")[:72]
    hashed_bytes = hashed_password.encode("utf-8")
    try:
        return bcrypt.checkpw(pwd_bytes, hashed_bytes)
    except Exception:
        return False


def _get_jwt_secret() -> bytes:
    """Đọc khóa ký JWT từ biến môi trường; từ chối khởi chạy ở production nếu thiếu hoặc yếu."""
    global _EPHEMERAL_SECRET
    env_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    is_prod = os.getenv("APP_ENV", "").strip().lower() == "production"

    if env_secret:
        if is_prod and len(env_secret) < 32:
            raise RuntimeError("JWT_SECRET_KEY phải có ít nhất 32 ký tự ở môi trường production")
        return env_secret.encode("utf-8")

    if is_prod:
        raise RuntimeError("Thiếu biến môi trường JWT_SECRET_KEY ở môi trường production")

    with _SECRET_LOCK:
        if _EPHEMERAL_SECRET is None:
            _EPHEMERAL_SECRET = secrets.token_urlsafe(48).encode("utf-8")
            logger.warning(
                "JWT_SECRET_KEY chưa được thiết lập; đang dùng khóa tạm trong RAM cho tiến trình hiện tại. "
                "Hãy đặt JWT_SECRET_KEY trong be/.env để giữ phiên đăng nhập sau khi khởi động lại server."
            )
        return _EPHEMERAL_SECRET


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * ((4 - len(segment) % 4) % 4)
    return base64.urlsafe_b64decode((segment + padding).encode("ascii"))


def _encode_jwt(payload: dict) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(_get_jwt_secret(), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def create_access_token(
    user_id: uuid.UUID,
    role: str = "USER",
    expires_seconds: Optional[int] = None,
) -> tuple[str, int]:
    """Tạo JWT access token chuẩn RFC 7519 (HS256) và trả về (token, expires_in)."""
    ttl = expires_seconds if expires_seconds is not None else ACCESS_TOKEN_EXPIRE_SECONDS
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + ttl,
    }
    return _encode_jwt(payload), ttl


def create_refresh_token(
    user_id: uuid.UUID,
    expires_seconds: Optional[int] = None,
) -> tuple[str, int]:
    """Tạo JWT refresh token dài hạn dùng để làm mới phiên."""
    ttl = expires_seconds if expires_seconds is not None else REFRESH_TOKEN_EXPIRE_SECONDS
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + ttl,
    }
    return _encode_jwt(payload), ttl


def _auth_error(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _is_jti_revoked(jti: str, now: float) -> bool:
    with _REVOKE_LOCK:
        exp = _REVOKED_JTIS.get(jti)
        if exp is None:
            return False
        if exp <= now:
            del _REVOKED_JTIS[jti]
            return False
        return True


def revoke_jti(jti: str, exp: float) -> None:
    now = time.time()
    if exp <= now:
        return
    with _REVOKE_LOCK:
        if len(_REVOKED_JTIS) >= _REVOKED_MAX_ENTRIES:
            expired = [k for k, v in _REVOKED_JTIS.items() if v <= now]
            for k in expired:
                del _REVOKED_JTIS[k]
            if len(_REVOKED_JTIS) >= _REVOKED_MAX_ENTRIES:
                oldest = min(_REVOKED_JTIS, key=lambda k: _REVOKED_JTIS[k])
                del _REVOKED_JTIS[oldest]
        _REVOKED_JTIS[jti] = exp


def clear_revoked_tokens() -> None:
    with _REVOKE_LOCK:
        _REVOKED_JTIS.clear()


def decode_token(token: str, expected_type: str = "access") -> dict:
    """Giải mã và xác thực chữ ký, thuật toán, hạn dùng, loại token và trạng thái thu hồi."""
    if not token or not isinstance(token, str):
        raise _auth_error("Thiếu token xác thực phiên")

    parts = token.strip().split(".")
    if len(parts) != 3:
        raise _auth_error("Token xác thực không đúng định dạng")

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        provided_sig = _b64url_decode(sig_b64)
    except Exception:
        raise _auth_error("Token xác thực không hợp lệ")

    if not isinstance(header, dict) or header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise _auth_error("Thuật toán token không được hỗ trợ")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(_get_jwt_secret(), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise _auth_error("Chữ ký token không hợp lệ")

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        raise _auth_error("Nội dung token không hợp lệ")

    if not isinstance(payload, dict):
        raise _auth_error("Nội dung token không hợp lệ")

    if payload.get("type") != expected_type:
        raise _auth_error("Loại token không hợp lệ cho thao tác này")

    now = time.time()
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or now >= exp:
        raise _auth_error("Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại")

    nbf = payload.get("nbf")
    if nbf is not None and (not isinstance(nbf, (int, float)) or now < nbf):
        raise _auth_error("Token chưa đến thời điểm hiệu lực")

    sub = payload.get("sub")
    try:
        uuid.UUID(str(sub))
    except (ValueError, TypeError):
        raise _auth_error("Định danh người dùng trong token không hợp lệ")

    jti = payload.get("jti")
    if not isinstance(jti, str) or not jti:
        raise _auth_error("Token thiếu mã định danh phiên")
    if _is_jti_revoked(jti, now):
        raise _auth_error("Phiên đăng nhập đã bị thu hồi, vui lòng đăng nhập lại")

    return payload


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Dependency bắt buộc có Bearer access token hợp lệ và tài khoản đang hoạt động."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise _auth_error("Vui lòng đăng nhập (thiếu header Authorization: Bearer <token>)")

    payload = decode_token(credentials.credentials, expected_type="access")
    user_id = uuid.UUID(payload["sub"])
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise _auth_error("Phiên đăng nhập không hợp lệ hoặc tài khoản không tồn tại")
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản này hiện đang bị khóa",
        )
    return user


def get_optional_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """Dependency tùy chọn: khách chưa gửi header -> None; đã gửi header thì phải hợp lệ."""
    if credentials is None:
        return None
    return get_current_user(credentials=credentials, db=db)


def is_jwt_enforced() -> bool:
    """Cờ chuyển tiếp AUTH_ENFORCE_JWT: 0 cho phép client Android cũ chưa gắn Bearer; 1 bắt buộc JWT 100%."""
    return os.getenv("AUTH_ENFORCE_JWT", "0").strip().lower() in ("1", "true", "yes", "on")


def assert_same_user(current_user: User, target_user_id: Optional[uuid.UUID]) -> uuid.UUID:
    """Đảm bảo người dùng chỉ thao tác trên tài nguyên thuộc sở hữu của chính mình."""
    if target_user_id is not None and current_user.id != target_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn không có quyền truy cập hoặc thay đổi dữ liệu của người dùng khác",
        )
    return current_user.id


def resolve_actor_user_id(
    current_user: Optional[User],
    target_user_id: Optional[uuid.UUID],
    require_db_user: Optional[Session] = None,
) -> uuid.UUID:
    """Xác định user thực hiện thao tác: luôn kiểm tra chống IDOR khi có Bearer; hỗ trợ chuyển tiếp khi AUTH_ENFORCE_JWT=0."""
    if current_user is not None:
        return assert_same_user(current_user, target_user_id)

    if is_jwt_enforced():
        raise _auth_error("Vui lòng đăng nhập (thiếu header Authorization: Bearer <token>)")

    if target_user_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Thiếu id_user (hoặc gửi header Authorization: Bearer <token>)",
        )

    if require_db_user is not None:
        user = require_db_user.query(User).filter(User.id == target_user_id).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy người dùng")
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản này hiện đang bị khóa",
            )

    return target_user_id


def resolve_optional_user_id(
    current_user: Optional[User],
    requested_user_id: Optional[uuid.UUID],
) -> Optional[uuid.UUID]:
    """Cho phép khách gọi API công khai; chặn IDOR khi có Bearer và chỉ cho phép ?user_id không token ở chế độ chuyển tiếp."""
    if requested_user_id is not None:
        if current_user is not None:
            return assert_same_user(current_user, requested_user_id)
        if is_jwt_enforced():
            raise _auth_error("Vui lòng gửi Bearer token khi yêu cầu dữ liệu cá nhân hóa theo user_id")
        return requested_user_id
    return current_user.id if current_user is not None else None
