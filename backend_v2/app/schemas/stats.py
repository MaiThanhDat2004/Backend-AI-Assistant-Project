"""
Schemas cho /stats/dashboard — gom số liệu phục vụ Stats screen + Chương 4.

Mỗi cụm dữ liệu ở đây gắn trực tiếp với 1 luận điểm trong báo cáo:
- vocab_mastery: phân phối từ vựng theo mức độ thuộc (SM-2 state) → defend cá nhân hóa
- activity_14d: streak hoạt động → defend engagement liên tục
- contract_metrics: tỷ lệ refusal + language retry → defend contract enforcement
- vocab_summary: snapshot ngắn để hiển thị header
"""
from typing import List
from pydantic import BaseModel


class MasteryBucket(BaseModel):
    """Một bucket trong phân phối SM-2: Mới / Đang học / Trẻ / Thành thạo."""
    label: str
    count: int


class ActivityPoint(BaseModel):
    """Số lần hoạt động (chat/review/stt/tts) trong 1 ngày."""
    date: str   # ISO yyyy-mm-dd
    count: int


class ContractMetrics(BaseModel):
    """Số liệu contract enforcement tổng hợp toàn bộ messages của user."""
    total_assistant_messages: int
    refusals: int
    refusal_rate: float                 # refusals / total
    language_retries: int               # số tin nhắn có retry_count > 0
    language_retry_rate: float
    avg_response_time_ms: float


class VocabSummary(BaseModel):
    total: int
    due_now: int
    reviewed_today: int
    streak_days: int


class PronunciationDailyAvg(BaseModel):
    """Điểm trung bình phát âm 1 ngày (cho line chart)."""
    date: str
    avg_score: float    # 0.0 nếu ngày đó không có attempt
    count: int          # số attempts trong ngày


class DashboardResponse(BaseModel):
    """Tất cả số liệu cần thiết cho 1 lần render Stats screen."""
    vocab_mastery: List[MasteryBucket]
    activity_14d: List[ActivityPoint]
    pronunciation_14d: List[PronunciationDailyAvg]
    contract_metrics: ContractMetrics
    vocab_summary: VocabSummary
