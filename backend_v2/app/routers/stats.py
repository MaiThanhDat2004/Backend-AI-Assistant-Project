"""
Stats router — gom số liệu cho Stats screen (dashboard).

KHÔNG đẻ ra endpoint nhỏ rời rạc cho mỗi chart. 1 lần gọi `/stats/dashboard`
trả về toàn bộ data cần thiết để render: vocab_mastery + activity_14d +
contract_metrics + vocab_summary. Frontend chỉ phải xử lý 1 future.

Why: giảm số request round-trip (mobile có thể chậm), đồng bộ snapshot data,
demo trông mượt hơn.
"""
import logging
from datetime import datetime, date, timezone, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, case
from sqlalchemy.orm import Session as DBSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.models.vocabulary import UserVocabulary
from app.models.message import Message
from app.models.session import Session as SessionModel
from app.models.log import Log
from app.models.pronunciation_attempt import PronunciationAttempt
from app.schemas.stats import (
    DashboardResponse, MasteryBucket, ActivityPoint,
    PronunciationDailyAvg, ContractMetrics, VocabSummary,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/stats", tags=["Stats"])


def _compute_streak(activity_set: set[date]) -> int:
    today = date.today()
    yesterday = today - timedelta(days=1)
    start = today if today in activity_set else (yesterday if yesterday in activity_set else None)
    streak = 0
    if start is not None:
        cur = start
        while cur in activity_set:
            streak += 1
            cur = cur - timedelta(days=1)
    return streak


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Snapshot toàn bộ số liệu Stats screen của user hiện tại.

    Bucket vocab_mastery (SM-2 dựa trên repetitions + interval):
    - Mới:       repetitions = 0
    - Đang học:  repetitions IN (1, 2)
    - Trẻ:       repetitions >= 3 AND interval_days < 21
    - Thành thạo: repetitions >= 3 AND interval_days >= 21
    """
    now = datetime.now(timezone.utc)
    user_id = current_user.id

    # ==========================================================
    # 1. vocab_mastery — 4 bucket SM-2
    # ==========================================================
    bucket_expr = case(
        (UserVocabulary.repetitions == 0, "new"),
        (UserVocabulary.repetitions <= 2, "learning"),
        (UserVocabulary.interval_days >= 21, "mastered"),
        else_="young",
    )
    rows = (
        db.query(bucket_expr.label("bucket"), func.count().label("c"))
        .filter(UserVocabulary.user_id == user_id)
        .group_by("bucket")
        .all()
    )
    counts = {r.bucket: r.c for r in rows}
    vocab_mastery = [
        MasteryBucket(label="Mới", count=counts.get("new", 0)),
        MasteryBucket(label="Đang học", count=counts.get("learning", 0)),
        MasteryBucket(label="Trẻ", count=counts.get("young", 0)),
        MasteryBucket(label="Thành thạo", count=counts.get("mastered", 0)),
    ]

    # ==========================================================
    # 2. activity_14d — số lần hoạt động (logs.success=true) mỗi ngày, 14 ngày gần nhất
    # ==========================================================
    since = now - timedelta(days=14)
    activity_rows = (
        db.query(func.date(Log.created_at).label("d"), func.count().label("c"))
        .filter(
            Log.user_id == user_id,
            Log.success.is_(True),
            Log.created_at >= since,
        )
        .group_by("d")
        .all()
    )
    by_date = {r.d: r.c for r in activity_rows if r.d is not None}
    activity_14d = []
    today = date.today()
    for i in range(13, -1, -1):
        d = today - timedelta(days=i)
        activity_14d.append(ActivityPoint(date=d.isoformat(), count=by_date.get(d, 0)))

    # ==========================================================
    # 3. contract_metrics — chỉ tính assistant messages trong sessions của user
    # ==========================================================
    base_msg = (
        db.query(Message)
        .join(SessionModel, Message.session_id == SessionModel.id)
        .filter(
            SessionModel.user_id == user_id,
            Message.role == "assistant",
        )
    )
    total_assistant = base_msg.count()
    refusals = base_msg.filter(Message.refusal_reason.isnot(None)).count()
    language_retries = base_msg.filter(Message.language_retry_count > 0).count()

    # avg response time từ logs (action_type chat hoặc chat_stream)
    avg_rt = (
        db.query(func.avg(Log.response_time_ms))
        .filter(
            Log.user_id == user_id,
            Log.action_type.in_(("chat", "chat_stream")),
            Log.success.is_(True),
        )
        .scalar()
    )

    contract_metrics = ContractMetrics(
        total_assistant_messages=total_assistant,
        refusals=refusals,
        refusal_rate=(refusals / total_assistant) if total_assistant else 0.0,
        language_retries=language_retries,
        language_retry_rate=(language_retries / total_assistant) if total_assistant else 0.0,
        avg_response_time_ms=float(avg_rt or 0.0),
    )

    # ==========================================================
    # 4. vocab_summary — quick header numbers (reuse logic /vocabulary/stats)
    # ==========================================================
    base_vocab = db.query(UserVocabulary).filter(UserVocabulary.user_id == user_id)
    total_vocab = base_vocab.count()
    due_now = base_vocab.filter(
        (UserVocabulary.next_review_at <= now)
        | (UserVocabulary.next_review_at.is_(None))
    ).count()
    reviewed_today = base_vocab.filter(
        UserVocabulary.last_reviewed_at >= now - timedelta(hours=24)
    ).count()

    activity_set = {p.date for p in activity_14d if p.count > 0}
    activity_set = {date.fromisoformat(d) for d in activity_set}
    # Streak có thể vượt 14 ngày — query đầy đủ
    full_dates = (
        db.query(func.date(Log.created_at))
        .filter(Log.user_id == user_id, Log.success.is_(True))
        .distinct()
        .all()
    )
    full_set = {row[0] for row in full_dates if row[0] is not None}
    streak = _compute_streak(full_set)

    vocab_summary = VocabSummary(
        total=total_vocab,
        due_now=due_now,
        reviewed_today=reviewed_today,
        streak_days=streak,
    )

    # ==========================================================
    # 5. pronunciation_14d — avg score mỗi ngày 14 ngày gần nhất
    # ==========================================================
    pron_rows = (
        db.query(
            func.date(PronunciationAttempt.created_at).label("d"),
            func.avg(PronunciationAttempt.score).label("avg_s"),
            func.count().label("c"),
        )
        .filter(
            PronunciationAttempt.user_id == user_id,
            PronunciationAttempt.created_at >= since,
        )
        .group_by("d")
        .all()
    )
    pron_by_date = {r.d: (float(r.avg_s or 0.0), r.c) for r in pron_rows if r.d is not None}
    pronunciation_14d = []
    for i in range(13, -1, -1):
        d = today - timedelta(days=i)
        avg_s, c = pron_by_date.get(d, (0.0, 0))
        pronunciation_14d.append(
            PronunciationDailyAvg(date=d.isoformat(), avg_score=round(avg_s, 3), count=c)
        )

    return DashboardResponse(
        vocab_mastery=vocab_mastery,
        activity_14d=activity_14d,
        pronunciation_14d=pronunciation_14d,
        contract_metrics=contract_metrics,
        vocab_summary=vocab_summary,
    )
