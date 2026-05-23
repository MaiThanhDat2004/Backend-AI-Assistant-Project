from typing import Optional, Literal
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class VocabularyCreate(BaseModel):
    """Request body cho POST /vocabulary. definition/example để trống → AI tự sinh."""
    word: str = Field(min_length=1, max_length=200)
    language: str = Field(min_length=2, max_length=10)
    definition: Optional[str] = Field(default=None, max_length=1000)
    example: Optional[str] = Field(default=None, max_length=1000)
    notes: Optional[str] = Field(default=None, max_length=500)
    source_message_id: Optional[str] = None
    # Nếu True và definition/example trống → backend gọi LLM sinh tự động
    auto_generate: bool = True


class VocabularyUpdate(BaseModel):
    definition: Optional[str] = Field(default=None, max_length=1000)
    example: Optional[str] = Field(default=None, max_length=1000)
    notes: Optional[str] = Field(default=None, max_length=500)


class VocabularyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    word: str
    language: str
    definition: Optional[str]
    example: Optional[str]
    notes: Optional[str]
    source_message_id: Optional[str]
    repetitions: int
    interval_days: int
    ease_factor: float
    last_reviewed_at: Optional[datetime]
    next_review_at: Optional[datetime]
    created_at: datetime


class ExtractRequest(BaseModel):
    """Yêu cầu trích xuất từ vựng từ 1 đoạn text (vd tin nhắn của AI)."""
    text: str = Field(min_length=10, max_length=5000)
    source_language: str = Field(min_length=2, max_length=10)
    explain_language: Optional[str] = Field(default=None, max_length=10)
    source_message_id: Optional[str] = None
    max_items: int = Field(default=5, ge=1, le=10)


class VocabularyCandidate(BaseModel):
    """Item trong response của /vocabulary/extract — chưa lưu DB."""
    word: str
    definition: Optional[str]
    example: Optional[str]


class ReviewRequest(BaseModel):
    """User chấm điểm 1 từ vừa ôn (mapping Anki style)."""
    rating: Literal["again", "hard", "good", "easy"]


class VocabStatsResponse(BaseModel):
    """Tổng quan tiến độ ôn tập của user — phục vụ home screen + báo cáo."""
    total: int                   # tổng số từ trong deck
    due_now: int                 # số từ tới hạn ôn
    learning: int                # số từ đang học (repetitions < 2)
    mastered: int                # số từ đã thuộc (repetitions >= 3 và interval >= 21d)
    reviewed_today: int          # số lần review trong 24h qua
    avg_ease_factor: float       # trung bình EF (chỉ số "khó" của deck)
    streak_days: int             # số ngày liên tiếp user có hoạt động (chat/review/stt/tts)
