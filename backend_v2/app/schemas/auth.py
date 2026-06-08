from typing import Optional
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(min_length=8, max_length=100)
    full_name: Optional[str] = Field(default=None, max_length=100)


class LoginRequest(BaseModel):
    username: str
    password: str
    device_info: Optional[str] = Field(default=None, max_length=255)


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_id: str
    username: str
    expires_in: int  # seconds


class UserResponse(BaseModel):
    id: str
    username: str
    email: str
    full_name: Optional[str]
    avatar_url: Optional[str]
    preferred_language: Optional[str]
    is_active: bool
    last_login_at: Optional[datetime]
    created_at: datetime


class UpdateProfileRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=100)
    avatar_url: Optional[str] = Field(default=None, max_length=500)
    preferred_language: Optional[str] = Field(default=None, max_length=10)


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=100)


class ResetPasswordRequest(BaseModel):
    # Self-service reset không cần email server: user phải biết CẢ username
    # lẫn email của chính tài khoản (2 thứ phải khớp cùng 1 user) rồi đặt
    # mật khẩu mới. Production thật nên thay bằng reset-qua-email.
    username: str
    email: EmailStr
    new_password: str = Field(min_length=8, max_length=100)
