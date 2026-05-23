"""
Unit test cho SM-2 algorithm.
Đảm bảo thuật toán cập nhật state đúng theo công thức gốc của Wozniak (1985).
"""
from datetime import datetime, timezone

from app.services.srs_service import (
    Rating, schedule_next_review, initial_schedule,
)


_NOW = datetime(2026, 5, 14, 12, 0, 0, tzinfo=timezone.utc)


def test_initial_schedule_due_immediately():
    """Từ mới tạo phải due ngay để user học lần đầu."""
    s = initial_schedule(now=_NOW)
    assert s.repetitions == 0
    assert s.interval_days == 0
    assert s.ease_factor == 2.5
    assert s.next_review_at == _NOW


def test_again_resets_repetitions():
    """User quên → repetitions reset về 0, interval=1, EF giảm."""
    s = schedule_next_review(
        rating=Rating.AGAIN,
        current_repetitions=5,
        current_interval_days=30,
        current_ease_factor=2.5,
        now=_NOW,
    )
    assert s.repetitions == 0
    assert s.interval_days == 1
    assert s.ease_factor < 2.5  # EF giảm khi quên


def test_first_correct_review_interval_1():
    """Lần đầu nhớ đúng (rep 0 → 1) → interval = 1 ngày."""
    s = schedule_next_review(
        rating=Rating.GOOD,
        current_repetitions=0,
        current_interval_days=0,
        current_ease_factor=2.5,
        now=_NOW,
    )
    assert s.repetitions == 1
    assert s.interval_days == 1
    assert s.ease_factor == 2.5  # Good (q=4) → EF không đổi


def test_second_correct_review_interval_6():
    """Lần 2 nhớ đúng (rep 1 → 2) → interval = 6 ngày."""
    s = schedule_next_review(
        rating=Rating.GOOD,
        current_repetitions=1,
        current_interval_days=1,
        current_ease_factor=2.5,
        now=_NOW,
    )
    assert s.repetitions == 2
    assert s.interval_days == 6


def test_third_review_uses_ease_factor():
    """Lần 3+ nhớ đúng → interval = previous_interval * EF."""
    s = schedule_next_review(
        rating=Rating.GOOD,
        current_repetitions=2,
        current_interval_days=6,
        current_ease_factor=2.5,
        now=_NOW,
    )
    assert s.repetitions == 3
    # 6 * 2.5 = 15
    assert s.interval_days == 15


def test_easy_bumps_ease_factor():
    """Easy (q=5) → EF tăng."""
    s = schedule_next_review(
        rating=Rating.EASY,
        current_repetitions=1,
        current_interval_days=1,
        current_ease_factor=2.5,
        now=_NOW,
    )
    assert s.ease_factor > 2.5


def test_hard_reduces_ease_factor():
    """Hard (q=3) → EF giảm, nhưng KHÔNG reset repetitions."""
    s = schedule_next_review(
        rating=Rating.HARD,
        current_repetitions=3,
        current_interval_days=15,
        current_ease_factor=2.5,
        now=_NOW,
    )
    assert s.ease_factor < 2.5
    assert s.repetitions == 4  # KHÔNG reset
    assert s.interval_days >= 1


def test_ease_factor_floor_at_1_3():
    """EF không được rơi xuống dưới 1.3 dù user toàn nhấn Again."""
    s = schedule_next_review(
        rating=Rating.AGAIN,
        current_repetitions=0,
        current_interval_days=1,
        current_ease_factor=1.3,
        now=_NOW,
    )
    assert s.ease_factor >= 1.3


def test_next_review_at_correctness():
    """next_review_at = now + interval_days (chính xác đến giây)."""
    s = schedule_next_review(
        rating=Rating.GOOD,
        current_repetitions=2,
        current_interval_days=6,
        current_ease_factor=2.5,
        now=_NOW,
    )
    delta = s.next_review_at - _NOW
    assert delta.days == s.interval_days
