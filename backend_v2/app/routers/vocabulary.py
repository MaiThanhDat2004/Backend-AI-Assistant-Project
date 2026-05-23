"""
Vocabulary router — CRUD cho sổ tay từ vựng cá nhân của user.

Khác biệt rõ với ChatGPT (defend Chương 4):
- ChatGPT không nhớ user đã học từ gì → mỗi session là độc lập
- App này lưu deck per-user → user quay lại ôn được, AI cá nhân hóa được
"""
import logging
import uuid
from datetime import datetime, date, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from app.models.log import Log

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.models.vocabulary import UserVocabulary
from app.schemas.vocabulary import (
    VocabularyCreate, VocabularyUpdate, VocabularyResponse,
    ReviewRequest, VocabStatsResponse,
    ExtractRequest, VocabularyCandidate,
)
from app.services.vocabulary_service import (
    generate_definition_and_example, extract_vocabulary_candidates,
)
from app.services.srs_service import (
    Rating, schedule_next_review, initial_schedule,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/vocabulary", tags=["Vocabulary"])


def _to_response(v: UserVocabulary) -> VocabularyResponse:
    return VocabularyResponse(
        id=str(v.id),
        word=v.word,
        language=v.language,
        definition=v.definition,
        example=v.example,
        notes=v.notes,
        source_message_id=str(v.source_message_id) if v.source_message_id else None,
        repetitions=v.repetitions,
        interval_days=v.interval_days,
        ease_factor=v.ease_factor,
        last_reviewed_at=v.last_reviewed_at,
        next_review_at=v.next_review_at,
        created_at=v.created_at,
    )


@router.post("/", response_model=VocabularyResponse, status_code=201)
async def create_vocab(
    body: VocabularyCreate,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Lưu 1 từ vào sổ tay. Nếu definition/example trống và auto_generate=True
    → backend gọi LLM tự sinh (giải thích bằng preferred_language của user,
    mặc định 'vi').
    """
    # 1. Check trùng (UNIQUE constraint sẽ bắt nhưng check trước để báo lỗi đẹp hơn)
    existing = (
        db.query(UserVocabulary)
        .filter(
            UserVocabulary.user_id == current_user.id,
            UserVocabulary.word == body.word,
            UserVocabulary.language == body.language,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Từ '{body.word}' đã có trong sổ tay của bạn",
        )

    # 2. Auto-generate definition/example nếu user không cung cấp
    definition = body.definition
    example = body.example
    if body.auto_generate and (not definition or not example):
        explain_lang = current_user.preferred_language or "vi"
        generated = await generate_definition_and_example(
            word=body.word,
            language=body.language,
            explain_in_language=explain_lang,
        )
        definition = definition or generated.get("definition")
        example = example or generated.get("example")

    # 3. Lưu DB
    source_uuid = None
    if body.source_message_id:
        try:
            source_uuid = uuid.UUID(body.source_message_id)
        except ValueError:
            pass  # source_message_id không hợp lệ → bỏ qua, không fail toàn bộ

    # Initial SRS schedule — từ mới được đặt next_review_at = now()
    # để xuất hiện ngay trong "due queue" cho lần học đầu
    initial = initial_schedule()

    vocab = UserVocabulary(
        user_id=current_user.id,
        word=body.word,
        language=body.language,
        definition=definition,
        example=example,
        notes=body.notes,
        source_message_id=source_uuid,
        repetitions=initial.repetitions,
        interval_days=initial.interval_days,
        ease_factor=initial.ease_factor,
        next_review_at=initial.next_review_at,
    )
    db.add(vocab)
    db.commit()
    db.refresh(vocab)
    return _to_response(vocab)


@router.get("/", response_model=list[VocabularyResponse])
def list_vocab(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    language: str | None = Query(default=None, description="Filter theo language code"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """List toàn bộ từ trong deck của user, có thể filter theo ngôn ngữ."""
    q = db.query(UserVocabulary).filter(UserVocabulary.user_id == current_user.id)
    if language:
        q = q.filter(UserVocabulary.language == language)
    items = q.order_by(UserVocabulary.created_at.desc()).limit(limit).offset(offset).all()
    return [_to_response(v) for v in items]


@router.post("/extract", response_model=list[VocabularyCandidate])
async def extract_candidates(
    body: ExtractRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Trích xuất 3-5 từ vựng "đáng học" từ 1 đoạn text (vd: response AI vừa nhận).

    Không lưu DB — trả về list candidates. User chọn cái nào muốn lưu rồi
    gọi POST /vocabulary (với auto_generate=False vì đã có definition).

    Đây là feature DIFFERENTIATING vs ChatGPT — ChatGPT không tự đề xuất
    từ đáng nhớ cho user. App này có (Chương 4 defend).
    """
    explain_lang = body.explain_language or current_user.preferred_language or "vi"
    items = await extract_vocabulary_candidates(
        text=body.text,
        source_language=body.source_language,
        explain_language=explain_lang,
        max_items=body.max_items,
    )
    return [VocabularyCandidate(**i) for i in items]


@router.get("/random", response_model=list[VocabularyResponse])
def random_vocab(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(default=20, ge=1, le=100),
):
    """
    Random N từ trong sổ tay user — dùng cho "Browse mode" khi không còn từ due.
    Cho phép user vẫn ôn được khi đã hoàn thành queue hôm nay.
    """
    items = (
        db.query(UserVocabulary)
        .filter(UserVocabulary.user_id == current_user.id)
        .order_by(func.random())
        .limit(limit)
        .all()
    )
    return [_to_response(v) for v in items]


@router.get("/due", response_model=list[VocabularyResponse])
def list_due_vocab(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(default=20, ge=1, le=100),
):
    """
    List các từ tới hạn ôn (next_review_at <= now()).
    Sắp xếp theo next_review_at tăng dần — từ "quá hạn" lâu nhất lên đầu.

    Đây là feed chính cho Review screen — feed này KHÔNG có ở ChatGPT.
    """
    now = datetime.now(timezone.utc)
    items = (
        db.query(UserVocabulary)
        .filter(
            UserVocabulary.user_id == current_user.id,
            # NULL next_review_at = từ cũ tạo trước khi SRS được wire → coi như due ngay
            (UserVocabulary.next_review_at <= now)
            | (UserVocabulary.next_review_at.is_(None)),
        )
        .order_by(UserVocabulary.next_review_at.asc().nulls_first())
        .limit(limit)
        .all()
    )
    return [_to_response(v) for v in items]


@router.get("/stats", response_model=VocabStatsResponse)
def get_stats(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Tổng quan tiến độ ôn tập của user.
    Dùng cho home screen ("Bạn còn N từ cần ôn") và Chương 4 báo cáo.
    """
    now = datetime.now(timezone.utc)
    base = db.query(UserVocabulary).filter(UserVocabulary.user_id == current_user.id)

    total = base.count()
    due_now = base.filter(
        (UserVocabulary.next_review_at <= now)
        | (UserVocabulary.next_review_at.is_(None))
    ).count()
    learning = base.filter(UserVocabulary.repetitions < 2).count()
    mastered = base.filter(
        UserVocabulary.repetitions >= 3,
        UserVocabulary.interval_days >= 21,
    ).count()
    reviewed_today = base.filter(
        UserVocabulary.last_reviewed_at >= now - timedelta(hours=24)
    ).count()
    avg_ef = db.query(func.avg(UserVocabulary.ease_factor)).filter(
        UserVocabulary.user_id == current_user.id
    ).scalar() or 2.5

    # ==========================================================
    # Streak — số ngày liên tiếp user có hoạt động
    # Tính từ bảng `logs` (đã ghi mọi chat/stt/tts/review của user).
    # Algorithm: lấy distinct date, đếm chuỗi liên tiếp tính từ hôm nay.
    # Edge case: nếu hôm nay chưa có activity nhưng hôm qua có → streak vẫn tính từ hôm qua.
    # ==========================================================
    activity_dates_raw = (
        db.query(func.date(Log.created_at))
        .filter(Log.user_id == current_user.id, Log.success.is_(True))
        .distinct()
        .all()
    )
    activity_set = {row[0] for row in activity_dates_raw if row[0] is not None}
    today = date.today()
    yesterday = today - timedelta(days=1)
    # Cho phép streak bắt đầu từ hôm qua nếu user chưa active hôm nay
    start = today if today in activity_set else (yesterday if yesterday in activity_set else None)
    streak = 0
    if start is not None:
        cur = start
        while cur in activity_set:
            streak += 1
            cur = cur - timedelta(days=1)

    return VocabStatsResponse(
        total=total,
        due_now=due_now,
        learning=learning,
        mastered=mastered,
        reviewed_today=reviewed_today,
        avg_ease_factor=round(float(avg_ef), 2),
        streak_days=streak,
    )


@router.get("/{vocab_id}", response_model=VocabularyResponse)
def get_vocab(
    vocab_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    v = (
        db.query(UserVocabulary)
        .filter(UserVocabulary.id == vocab_id, UserVocabulary.user_id == current_user.id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Không tìm thấy từ này")
    return _to_response(v)


@router.post("/{vocab_id}/review", response_model=VocabularyResponse)
def review_vocab(
    vocab_id: str,
    body: ReviewRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    User chấm điểm 1 từ vừa ôn → áp dụng SM-2 update state.

    Đây là core của Spaced Repetition. Mỗi lần gọi:
    - Cập nhật repetitions, interval_days, ease_factor theo thuật toán
    - Set next_review_at = now + interval_days
    - Đẩy last_reviewed_at = now
    """
    v = (
        db.query(UserVocabulary)
        .filter(UserVocabulary.id == vocab_id, UserVocabulary.user_id == current_user.id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Không tìm thấy từ này")

    rating = Rating[body.rating.upper()]
    now = datetime.now(timezone.utc)
    new_state = schedule_next_review(
        rating=rating,
        current_repetitions=v.repetitions,
        current_interval_days=v.interval_days,
        current_ease_factor=v.ease_factor,
        now=now,
    )
    v.repetitions = new_state.repetitions
    v.interval_days = new_state.interval_days
    v.ease_factor = new_state.ease_factor
    v.next_review_at = new_state.next_review_at
    v.last_reviewed_at = now
    db.commit()
    db.refresh(v)
    return _to_response(v)


@router.put("/{vocab_id}", response_model=VocabularyResponse)
def update_vocab(
    vocab_id: str,
    body: VocabularyUpdate,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    v = (
        db.query(UserVocabulary)
        .filter(UserVocabulary.id == vocab_id, UserVocabulary.user_id == current_user.id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Không tìm thấy từ này")
    if body.definition is not None:
        v.definition = body.definition
    if body.example is not None:
        v.example = body.example
    if body.notes is not None:
        v.notes = body.notes
    db.commit()
    db.refresh(v)
    return _to_response(v)


@router.delete("/{vocab_id}", status_code=204)
def delete_vocab(
    vocab_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    v = (
        db.query(UserVocabulary)
        .filter(UserVocabulary.id == vocab_id, UserVocabulary.user_id == current_user.id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Không tìm thấy từ này")
    db.delete(v)
    db.commit()
