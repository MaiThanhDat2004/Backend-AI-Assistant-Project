from typing import Optional, Literal, List
from pydantic import BaseModel, Field


class STTResponse(BaseModel):
    text: str
    language_detected: Optional[str] = None


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    language_code: str = Field(default="vi", max_length=10)
    slow: bool = False


# ==========================================================
# Pronunciation scoring
# ==========================================================
class PronunciationWord(BaseModel):
    """Một từ trong alignment kết quả phát âm."""
    ref: Optional[str] = None        # từ trong reference
    got: Optional[str] = None        # từ user thực đọc
    status: Literal["match", "wrong", "missing", "extra"]
    # Whisper word-level confidence — chỉ có khi match/extra (từ có audio thực)
    # < 0.7 = "phát âm chưa rõ", >= 0.7 = phát âm tốt
    confidence: Optional[float] = None


class PronunciationResponse(BaseModel):
    """
    Kết quả chấm phát âm.

    score ∈ [0, 1]: tỷ lệ từ user đọc đúng so với reference.
    rating: phân loại UI dễ hiển thị màu.
    attempt_id: ID của lịch sử attempt vừa lưu (dùng để link sau)
    """
    attempt_id: Optional[str] = None
    score: float = Field(ge=0.0, le=1.0)
    rating: Literal["good", "fair", "needs_work"]
    transcription: str               # Whisper transcribe được
    reference: str                   # text mục tiêu
    words: List[PronunciationWord]   # alignment chi tiết
    wrong_words: List[str]           # ref words user đọc sai / thiếu


# ==========================================================
# Lịch sử attempts + stats
# ==========================================================
class PronunciationAttemptResponse(BaseModel):
    id: str
    reference_text: str
    transcription: str
    score: float
    rating: str
    language: Optional[str] = None
    wrong_words: List[str] = []
    # Word-level alignment — recompute từ ref + transcription bằng difflib.
    # KHÔNG lưu trong DB (tránh phình bảng), tính khi list để Flutter render lại detail.
    words: List[PronunciationWord] = []
    created_at: str  # ISO


class PronunciationStatsResponse(BaseModel):
    """Tổng quan tiến độ phát âm — phục vụ Pronunciation screen header."""
    total_attempts: int
    avg_score_week: float        # avg score 7 ngày gần nhất, 0.0 nếu chưa có
    best_score: float            # điểm cao nhất từng đạt
    streak_days: int             # số ngày liên tiếp có ít nhất 1 attempt
    by_language: dict[str, int]  # {"en": 12, "vi": 3, ...}


# ==========================================================
# Pronunciation coaching — LLM gen hướng dẫn lưỡi/môi/hơi cho từ sai
# ==========================================================
class PronunciationCoachRequest(BaseModel):
    reference_text: str = Field(min_length=1, max_length=2000)
    transcription: str = Field(default="", max_length=2000)
    language: str = Field(default="en", max_length=10)
    wrong_words: List[str] = Field(default_factory=list, max_length=10)


class PronunciationCoachItem(BaseModel):
    word: str
    phoneme: str         # IPA hoặc mô tả ngắn ("/θ/", "âm tr")
    heard_as: str = ""   # Whisper nghe người dùng đọc thành gì
    context: str = ""    # ảnh hưởng nghĩa trong câu cụ thể
    kind: str = "wrong"  # "wrong" | "missing" | "unclear"
    tongue: str          # vị trí + cử động lưỡi
    lips: str            # khẩu hình môi
    airflow: str         # cách thở/dùng thanh quản
    tip: str             # mẹo luyện cụ thể


class PronunciationCoachResponse(BaseModel):
    summary: str
    items: List[PronunciationCoachItem]
