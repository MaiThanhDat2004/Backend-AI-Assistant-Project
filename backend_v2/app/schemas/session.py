from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field


class CreateSessionRequest(BaseModel):
    template_id: Optional[str] = None
    title: Optional[str] = Field(default=None, max_length=150)
    response_language: str = Field(max_length=10)
    context_prompt: Optional[str] = None  # phần TÙY CHỈNH thêm của user (không bắt buộc)


class UpdateSessionRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=150)
    context_prompt: Optional[str] = None
    is_archived: Optional[bool] = None


class SessionResponse(BaseModel):
    id: str
    user_id: str
    template_id: Optional[str]
    title: Optional[str]
    response_language: str
    context_prompt: Optional[str]
    is_archived: bool
    created_at: datetime
    updated_at: datetime
    message_count: int = 0  # tổng số message trong session (tiện cho UI)
