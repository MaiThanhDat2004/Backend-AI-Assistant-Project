"""
Spaced Repetition Service — implementation thuật toán SM-2.

Đóng góp khoa học (defend Chương 4):
  Đây là thuật toán có CƠ SỞ NGHIÊN CỨU, không phải ad-hoc:
  - Tác giả: Piotr Wozniak (1985), được sử dụng trong SuperMemo, Anki, RemNote
  - Reference: "Optimization of repetition spacing in the practice of learning"
  - Đầu vào: chất lượng nhớ (0-5), state cũ (ease_factor, interval, repetitions)
  - Đầu ra: state mới + ngày ôn tiếp theo

Khác biệt với ChatGPT:
  ChatGPT không track tiến độ học của user → mỗi lần phải hỏi lại
  App này theo dõi state per-word per-user → chỉ hiện từ user CHƯA THUỘC

Mapping rating từ UI:
  - Again (1) → q=2: quên, restart từ đầu
  - Hard (2)  → q=3: khó nhớ, interval rút lại
  - Good (3)  → q=4: bình thường (default)
  - Easy (4)  → q=5: dễ, interval kéo dài

Công thức cập nhật ease_factor (EF):
  EF' = EF + (0.1 - (5-q) * (0.08 + (5-q)*0.02))
  EF' = max(1.3, EF')   # tránh EF rơi xuống quá thấp

Công thức cập nhật interval:
  q < 3:  interval = 1 (restart)
  q >= 3:
    rep == 0: interval = 1
    rep == 1: interval = 6
    rep >= 2: interval = round(interval_prev * EF)
"""
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from enum import Enum


class Rating(Enum):
    AGAIN = 1   # forgot
    HARD = 2    # remembered with difficulty
    GOOD = 3    # remembered correctly (default)
    EASY = 4    # remembered easily


# Map Rating → q-value của SM-2 (5-point scale gốc)
_RATING_TO_Q = {
    Rating.AGAIN: 2,
    Rating.HARD: 3,
    Rating.GOOD: 4,
    Rating.EASY: 5,
}


@dataclass
class ReviewState:
    """Trạng thái 1 thẻ học sau khi review."""
    repetitions: int        # số lần ôn liên tiếp đúng
    interval_days: int      # số ngày tới lần ôn tiếp
    ease_factor: float      # 1.3 — 2.5+ (cao = dễ nhớ)
    next_review_at: datetime


def schedule_next_review(
    rating: Rating,
    current_repetitions: int,
    current_interval_days: int,
    current_ease_factor: float,
    now: datetime | None = None,
) -> ReviewState:
    """
    Áp dụng SM-2 để tính lịch ôn tiếp theo.

    :param rating: chất lượng nhớ (từ UI: Again/Hard/Good/Easy)
    :param current_*: state hiện tại (lấy từ DB)
    :param now: optional override để testable
    """
    q = _RATING_TO_Q[rating]
    now = now or datetime.now(timezone.utc)

    # 1. Update ease_factor
    new_ef = current_ease_factor + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    new_ef = max(1.3, new_ef)

    # 2. Update repetitions + interval
    if q < 3:
        # Quên → restart
        new_repetitions = 0
        new_interval = 1
    else:
        new_repetitions = current_repetitions + 1
        if new_repetitions == 1:
            new_interval = 1
        elif new_repetitions == 2:
            new_interval = 6
        else:
            # Lần 3 trở đi: interval cũ × ease_factor mới
            new_interval = max(1, round(current_interval_days * new_ef))

    next_at = now + timedelta(days=new_interval)
    return ReviewState(
        repetitions=new_repetitions,
        interval_days=new_interval,
        ease_factor=round(new_ef, 4),
        next_review_at=next_at,
    )


def initial_schedule(now: datetime | None = None) -> ReviewState:
    """
    State ban đầu khi user mới lưu từ. Đặt next_review_at = now ngay
    để từ xuất hiện trong "due queue" cho lần học đầu tiên.
    """
    now = now or datetime.now(timezone.utc)
    return ReviewState(
        repetitions=0,
        interval_days=0,
        ease_factor=2.5,
        next_review_at=now,
    )
