from typing import Optional
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    session_id: str
    content: str = Field(min_length=1)
    input_type: str = Field(default="text", pattern="^(text|voice)$")
    audio_url: Optional[str] = None  # nếu nhập từ giọng nói thì lưu URL audio


class MessageResponse(BaseModel):
    # protected_namespaces=() để Pydantic không cảnh báo về field "model_used"
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    id: str
    session_id: str
    role: str
    content: str
    input_type: str
    audio_url: Optional[str]
    model_used: Optional[str]
    token_count: Optional[int]
    # Contract enforcement metrics — Flutter có thể dùng để hiển thị UI khác
    # (ví dụ: tin nhắn refusal có badge "Off-scope", tin nhắn retry có icon ⚠)
    language_detected: Optional[str] = None
    language_retry_count: int = 0
    refusal_reason: Optional[str] = None
    created_at: datetime


class ChatResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    user_message: MessageResponse
    assistant_message: MessageResponse
    response_time_ms: float
    model_used: str


# ============================================================
# Layer 4 — Grammar Correction
# ============================================================

class CorrectionDiffSegment(BaseModel):
    type: str = Field(pattern="^(keep|remove|add)$")
    text: str


class CorrectionResponse(BaseModel):
    """Structured grammar correction output + next-utterance suggestions.

    Cố tình KHÔNG include user_text raw để tránh leak — frontend đã có
    message gốc qua message_id.

    next_suggestions = 3 câu USER có thể nói tiếp dựa trên AI response.
    Câu đầu thường là phiên bản đã sửa nếu has_error=true.
    """
    has_error: bool
    wrong: str
    corrected: str
    diff: list[CorrectionDiffSegment]
    explanation: str
    next_suggestions: list[str] = []
