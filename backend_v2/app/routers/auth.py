import os
import uuid as uuid_lib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from app.core.database import get_db
from app.core.config import settings
from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    get_current_user,
)
from app.models.user import User
from app.models.refresh_token import RefreshToken
from app.schemas.auth import (
    RegisterRequest,
    LoginRequest,
    RefreshTokenRequest,
    TokenResponse,
    UserResponse,
    UpdateProfileRequest,
    ChangePasswordRequest,
    ResetPasswordRequest,
)
from app.schemas.common import MessageResponse

router = APIRouter(prefix="/auth", tags=["Auth"])


def _create_token_pair(
    db: DBSession, user: User, device_info: str | None = None
) -> TokenResponse:
    """Helper tạo cặp access + refresh token, lưu refresh token vào DB."""
    access_token = create_access_token({"sub": str(user.id), "username": user.username})

    refresh_raw = generate_refresh_token()
    refresh_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_raw),
        device_info=device_info,
        expires_at=datetime.now(timezone.utc)
        + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(refresh_record)
    db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_raw,
        user_id=str(user.id),
        username=user.username,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, db: DBSession = Depends(get_db)):
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=400, detail="Username already exists")
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(status_code=400, detail="Email already exists")

    user = User(
        username=body.username,
        email=body.email,
        password_hash=hash_password(body.password),
        full_name=body.full_name,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return _create_token_pair(db, user)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: DBSession = Depends(get_db)):
    # Cho đăng nhập bằng username HOẶC email, không phân biệt hoa/thường —
    # đúng như label "TÊN ĐĂNG NHẬP HOẶC EMAIL" ở app. Trim khoảng trắng thừa.
    ident = (body.username or "").strip()
    user = (
        db.query(User)
        .filter(
            (func.lower(User.username) == ident.lower())
            | (func.lower(User.email) == ident.lower())
        )
        .first()
    )
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sai tên đăng nhập hoặc mật khẩu",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated"
        )

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()

    # Dọn token đã revoke hoặc hết hạn của user này để bảng không phình
    now = datetime.now(timezone.utc)
    db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id,
        (RefreshToken.revoked_at.isnot(None)) | (RefreshToken.expires_at < now),
    ).delete(synchronize_session=False)
    db.commit()

    return _create_token_pair(db, user, device_info=body.device_info)


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(body: ResetPasswordRequest, db: DBSession = Depends(get_db)):
    """
    Đặt lại mật khẩu kiểu self-service (không cần email server):
    user phải nhập đúng CẢ username lẫn email của cùng 1 tài khoản. Khớp →
    đổi mật khẩu + thu hồi mọi refresh token cũ (buộc đăng nhập lại).

    Lưu ý: đây là bản đơn giản cho demo. Production nên reset qua link/mã
    gửi vào email để xác minh danh tính thật.
    """
    ident = (body.username or "").strip()
    email = (body.email or "").strip()
    user = (
        db.query(User)
        .filter(
            func.lower(User.username) == ident.lower(),
            func.lower(User.email) == email.lower(),
        )
        .first()
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tài khoản khớp tên đăng nhập và email",
        )

    user.password_hash = hash_password(body.new_password)
    # Thu hồi tất cả refresh token cũ — mọi thiết bị phải đăng nhập lại
    db.query(RefreshToken).filter(
        RefreshToken.user_id == user.id,
        RefreshToken.revoked_at.is_(None),
    ).update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
    db.commit()

    return MessageResponse(message="Đặt lại mật khẩu thành công. Hãy đăng nhập lại.")


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(body: RefreshTokenRequest, db: DBSession = Depends(get_db)):
    """Đổi refresh token cũ lấy cặp token mới (rotation)"""
    token_hash = hash_refresh_token(body.refresh_token)
    record = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == token_hash)
        .first()
    )

    if not record:
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    if record.revoked_at:
        raise HTTPException(status_code=401, detail="Refresh token has been revoked")
    if record.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Refresh token expired")

    user = db.query(User).filter(User.id == record.user_id).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or deactivated")

    # Revoke token cũ (rotation pattern - bảo mật hơn)
    record.revoked_at = datetime.now(timezone.utc)
    db.commit()

    return _create_token_pair(db, user, device_info=record.device_info)


@router.post("/logout", response_model=MessageResponse)
def logout(
    body: RefreshTokenRequest,
    db: DBSession = Depends(get_db),
):
    """
    Logout: chỉ cần refresh token (không yêu cầu access token hợp lệ).
    Cho phép logout ngay cả khi access token đã hết hạn — phổ biến trên Flutter.
    """
    token_hash = hash_refresh_token(body.refresh_token)
    record = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == token_hash)
        .first()
    )
    if record and not record.revoked_at:
        record.revoked_at = datetime.now(timezone.utc)
        db.commit()

    return MessageResponse(message="Logged out successfully")


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return UserResponse(
        id=str(current_user.id),
        username=current_user.username,
        email=current_user.email,
        full_name=current_user.full_name,
        avatar_url=current_user.avatar_url,
        preferred_language=current_user.preferred_language,
        is_active=current_user.is_active,
        last_login_at=current_user.last_login_at,
        created_at=current_user.created_at,
    )


@router.put("/me", response_model=UserResponse)
def update_profile(
    body: UpdateProfileRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if body.full_name is not None:
        current_user.full_name = body.full_name
    if body.avatar_url is not None:
        current_user.avatar_url = body.avatar_url
    if body.preferred_language is not None:
        current_user.preferred_language = body.preferred_language

    db.commit()
    db.refresh(current_user)

    return UserResponse(
        id=str(current_user.id),
        username=current_user.username,
        email=current_user.email,
        full_name=current_user.full_name,
        avatar_url=current_user.avatar_url,
        preferred_language=current_user.preferred_language,
        is_active=current_user.is_active,
        last_login_at=current_user.last_login_at,
        created_at=current_user.created_at,
    )


# ==========================================================
# Avatar upload — multipart file → save tới disk → return URL
# ==========================================================
_AVATAR_DIR = Path("uploads") / "avatars"
_AVATAR_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
_AVATAR_ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


@router.post("/avatar", response_model=UserResponse)
async def upload_avatar(
    file: UploadFile = File(...),
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Upload ảnh đại diện. Validate kích thước + format, lưu vào
    `uploads/avatars/{user_id}_{ts}.ext` rồi update user.avatar_url
    sang URL relative `/uploads/avatars/...` (frontend ghép baseUrl).
    """
    image_bytes = await file.read()
    if len(image_bytes) > _AVATAR_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Ảnh quá lớn (tối đa 5MB)")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in _AVATAR_ALLOWED_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Định dạng không hỗ trợ. Cho phép: {', '.join(sorted(_AVATAR_ALLOWED_EXTS))}",
        )

    _AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{current_user.id}_{uuid_lib.uuid4().hex[:8]}{ext}"
    path = _AVATAR_DIR / filename
    with open(path, "wb") as f:
        f.write(image_bytes)

    # Lưu URL relative — main.py mount StaticFiles tại /uploads
    current_user.avatar_url = f"/uploads/avatars/{filename}"
    db.commit()
    db.refresh(current_user)

    return UserResponse(
        id=str(current_user.id),
        username=current_user.username,
        email=current_user.email,
        full_name=current_user.full_name,
        avatar_url=current_user.avatar_url,
        preferred_language=current_user.preferred_language,
        is_active=current_user.is_active,
        last_login_at=current_user.last_login_at,
        created_at=current_user.created_at,
    )


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    body: ChangePasswordRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not verify_password(body.old_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Old password is incorrect")

    current_user.password_hash = hash_password(body.new_password)
    db.commit()

    # Revoke tất cả refresh token của user (bắt login lại trên mọi device)
    db.query(RefreshToken).filter(
        RefreshToken.user_id == current_user.id,
        RefreshToken.revoked_at.is_(None),
    ).update({"revoked_at": datetime.now(timezone.utc)})
    db.commit()

    return MessageResponse(message="Password changed successfully")
