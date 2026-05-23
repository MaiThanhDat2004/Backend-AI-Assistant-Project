import asyncio
import time
import logging
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session as DBSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.models.log import Log
from app.models.pronunciation_attempt import PronunciationAttempt
from app.schemas.audio import (
    STTResponse, TTSRequest,
    PronunciationResponse, PronunciationWord,
    PronunciationAttemptResponse, PronunciationStatsResponse,
    PronunciationCoachRequest, PronunciationCoachResponse,
    PronunciationCoachItem,
)
from app.services.audio_service import (
    speech_to_text, speech_to_text_with_words, text_to_speech,
)
from app.services.pronunciation_service import (
    score_pronunciation, generate_coaching,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/audio", tags=["Audio"])

STT_MAX_BYTES = 25 * 1024 * 1024  # 25 MB


@router.post("/stt", response_model=STTResponse)
async def speech_to_text_endpoint(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Speech-to-Text (Whisper).

    :param file: file audio (mp3, mp4, wav, m4a...)
    :param language: mã ngôn ngữ gợi ý (vi, en, ja...). Nếu không truyền → Whisper tự detect.
    """
    audio_bytes = await file.read()

    if len(audio_bytes) > STT_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Audio file too large (max 25 MB)")

    start = time.time()
    error_msg = None
    text = None
    detected_lang = None

    try:
        # Chạy trong thread pool để không block event loop (Whisper là CPU-bound)
        text, detected_lang = await asyncio.to_thread(
            speech_to_text,
            audio_bytes,
            file.filename or "audio.mp4",
            language,
        )
    except Exception as e:
        error_msg = str(e)
        logger.exception("STT failed")

    elapsed_ms = (time.time() - start) * 1000

    db.add(
        Log(
            user_id=current_user.id,
            action_type="stt",
            model_used="whisper",
            response_time_ms=round(elapsed_ms, 2),
            success=error_msg is None,
            error_message=error_msg,
        )
    )
    db.commit()

    if error_msg:
        raise HTTPException(status_code=500, detail=f"STT error: {error_msg}")

    return STTResponse(text=text, language_detected=detected_lang)


@router.post("/tts")
async def text_to_speech_endpoint(
    body: TTSRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Text-to-Speech (gTTS) — trả về audio MP3 bytes"""
    start = time.time()
    error_msg = None
    audio_bytes = None

    try:
        # Chạy trong thread pool để không block event loop (gTTS là I/O-bound blocking)
        audio_bytes = await asyncio.to_thread(
            text_to_speech, body.text, body.language_code, body.slow
        )
    except ValueError as e:
        error_msg = str(e)
    except Exception as e:
        error_msg = str(e)
        logger.exception("TTS failed")

    elapsed_ms = (time.time() - start) * 1000

    db.add(
        Log(
            user_id=current_user.id,
            action_type="tts",
            model_used="gtts",
            response_time_ms=round(elapsed_ms, 2),
            success=error_msg is None,
            error_message=error_msg,
        )
    )
    db.commit()

    if error_msg:
        # ValueError → 400, lỗi khác → 500
        status_code = 400 if "not supported" in error_msg.lower() else 500
        raise HTTPException(status_code=status_code, detail=f"TTS error: {error_msg}")

    return Response(content=audio_bytes, media_type="audio/mpeg")


@router.post("/pronunciation", response_model=PronunciationResponse)
async def pronunciation_endpoint(
    file: UploadFile = File(...),
    reference_text: str = Form(...),
    language: str | None = Form(default=None),
    session_id: str | None = Form(default=None),
    message_id: str | None = Form(default=None),
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Chấm điểm phát âm + LƯU vào `pronunciation_attempts`:
    - Multipart: file (audio user vừa thu) + reference_text (text mục tiêu)
    - Optional: session_id, message_id (gắn attempt vào context chat — null OK)
    - Backend: Whisper transcribe → align word-level → score → SAVE → trả về kèm attempt_id

    Khác với STT (chỉ transcribe), endpoint này:
    1. So sánh transcription với reference text — đo ĐÚNG/SAI từng từ
    2. Lưu kết quả để đo TIẾN BỘ qua thời gian (Chương 4 defense)
    """
    audio_bytes = await file.read()

    if len(audio_bytes) > STT_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Audio file too large (max 25 MB)")

    if not reference_text or not reference_text.strip():
        raise HTTPException(status_code=400, detail="reference_text is required")

    start = time.time()
    error_msg = None
    result = None
    attempt_id: str | None = None

    try:
        # Whisper transcribe with word-level confidence
        text, _detected, word_probs = await asyncio.to_thread(
            speech_to_text_with_words,
            audio_bytes,
            file.filename or "audio.mp4",
            language,
        )
        # Map từ "got" word → confidence để gắn vào alignment result
        # Whisper words có thể không match 1-1 với token alignment nên dùng dict lookup
        # case-insensitive + strip punct cho match dễ
        import re as _re
        def _norm(s: str) -> str:
            return _re.sub(r"[^\w]", "", s.lower())
        conf_by_word: dict[str, float] = {}
        for w in word_probs:
            key = _norm(w["word"])
            if key:
                # Nếu trùng từ — lấy probability cao nhất (giả định user đọc đúng ít nhất 1 lần)
                conf_by_word[key] = max(conf_by_word.get(key, 0.0), w["probability"])

        score_obj = score_pronunciation(reference_text=reference_text, transcription=text)

        # Map score → rating cho UI (kết hợp word_accuracy + low-conf penalty)
        # Nếu có nhiều từ confidence < 0.7 → giảm rating dù transcription match
        low_conf_count = sum(
            1 for w in word_probs if w["probability"] < 0.7
        )
        total_words = max(len(word_probs), 1)
        conf_factor = 1.0 - (low_conf_count / total_words) * 0.3  # max -30% nếu tất cả low conf
        adjusted_score = score_obj.score * conf_factor

        if adjusted_score >= 0.85:
            rating = "good"
        elif adjusted_score >= 0.60:
            rating = "fair"
        else:
            rating = "needs_work"

        sess_uuid = _parse_uuid(session_id)
        msg_uuid = _parse_uuid(message_id)

        attempt = PronunciationAttempt(
            user_id=current_user.id,
            session_id=sess_uuid,
            message_id=msg_uuid,
            reference_text=reference_text,
            transcription=score_obj.transcription,
            score=round(adjusted_score, 3),
            rating=rating,
            language=language,
            wrong_words=score_obj.wrong_words,
        )
        db.add(attempt)
        db.flush()
        attempt_id = str(attempt.id)

        # Bổ sung confidence vào mỗi word từ alignment
        words_with_conf = []
        for w in score_obj.words:
            conf = None
            if w.got:
                conf = conf_by_word.get(_norm(w.got))
            words_with_conf.append(PronunciationWord(
                ref=w.ref, got=w.got, status=w.status, confidence=conf,
            ))

        result = PronunciationResponse(
            attempt_id=attempt_id,
            score=round(adjusted_score, 3),
            rating=rating,
            transcription=score_obj.transcription,
            reference=score_obj.reference,
            words=words_with_conf,
            wrong_words=score_obj.wrong_words,
        )
    except HTTPException:
        raise
    except Exception as e:
        error_msg = str(e)
        logger.exception("Pronunciation scoring failed")

    elapsed_ms = (time.time() - start) * 1000

    db.add(
        Log(
            user_id=current_user.id,
            action_type="pronunciation",
            model_used="whisper+difflib",
            response_time_ms=round(elapsed_ms, 2),
            success=error_msg is None,
            error_message=error_msg,
        )
    )
    db.commit()

    if error_msg:
        raise HTTPException(status_code=500, detail=f"Pronunciation error: {error_msg}")

    return result


def _parse_uuid(s: str | None) -> uuid.UUID | None:
    if not s:
        return None
    try:
        return uuid.UUID(s)
    except (ValueError, TypeError):
        return None


@router.get("/pronunciation/history", response_model=list[PronunciationAttemptResponse])
def list_pronunciation_history(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    language: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """Lịch sử attempts của user — phục vụ Pronunciation screen list."""
    q = db.query(PronunciationAttempt).filter(
        PronunciationAttempt.user_id == current_user.id
    )
    if language:
        q = q.filter(PronunciationAttempt.language == language)
    items = (
        q.order_by(PronunciationAttempt.created_at.desc())
        .limit(limit)
        .offset(offset)
        .all()
    )
    # Re-align mỗi attempt để có words detail cho UI (rẻ vì difflib + nhỏ)
    results = []
    for a in items:
        words = []
        try:
            s = score_pronunciation(a.reference_text, a.transcription)
            words = [
                PronunciationWord(ref=w.ref, got=w.got, status=w.status)
                for w in s.words
            ]
        except Exception:
            pass
        results.append(PronunciationAttemptResponse(
            id=str(a.id),
            reference_text=a.reference_text,
            transcription=a.transcription,
            score=a.score,
            rating=a.rating,
            language=a.language,
            wrong_words=list(a.wrong_words or []),
            words=words,
            created_at=a.created_at.isoformat(),
        ))
    return results


@router.get("/pronunciation/stats", response_model=PronunciationStatsResponse)
def pronunciation_stats(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tổng quan tiến độ phát âm: tổng / avg tuần / best / streak / phân bố ngôn ngữ."""
    base = db.query(PronunciationAttempt).filter(
        PronunciationAttempt.user_id == current_user.id
    )
    total = base.count()

    if total == 0:
        return PronunciationStatsResponse(
            total_attempts=0, avg_score_week=0.0, best_score=0.0,
            streak_days=0, by_language={},
        )

    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)
    avg_week = (
        db.query(func.avg(PronunciationAttempt.score))
        .filter(
            PronunciationAttempt.user_id == current_user.id,
            PronunciationAttempt.created_at >= week_ago,
        )
        .scalar()
    )
    best = (
        db.query(func.max(PronunciationAttempt.score))
        .filter(PronunciationAttempt.user_id == current_user.id)
        .scalar()
    )

    # Streak: số ngày liên tiếp có >= 1 attempt
    activity_rows = (
        db.query(func.date(PronunciationAttempt.created_at))
        .filter(PronunciationAttempt.user_id == current_user.id)
        .distinct()
        .all()
    )
    activity_set = {row[0] for row in activity_rows if row[0] is not None}
    today = date.today()
    yesterday = today - timedelta(days=1)
    start = today if today in activity_set else (yesterday if yesterday in activity_set else None)
    streak = 0
    if start is not None:
        cur = start
        while cur in activity_set:
            streak += 1
            cur = cur - timedelta(days=1)

    # Group by language
    lang_rows = (
        db.query(
            PronunciationAttempt.language,
            func.count().label("c"),
        )
        .filter(PronunciationAttempt.user_id == current_user.id)
        .group_by(PronunciationAttempt.language)
        .all()
    )
    by_lang = {(r.language or "unknown"): r.c for r in lang_rows}

    return PronunciationStatsResponse(
        total_attempts=total,
        avg_score_week=round(float(avg_week or 0.0), 3),
        best_score=round(float(best or 0.0), 3),
        streak_days=streak,
        by_language=by_lang,
    )


# ==========================================================
# Pronunciation coaching — LLM gen hướng dẫn lưỡi/môi/hơi cho từ sai
# ==========================================================
@router.post("/pronunciation/coach", response_model=PronunciationCoachResponse)
async def pronunciation_coach_endpoint(
    payload: PronunciationCoachRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Sinh hướng dẫn phát âm chi tiết cho các từ sai (vị trí lưỡi, môi, hơi thở).

    Khác `/pronunciation` (chấm điểm): endpoint này CHỈ gọi LLM gen coaching,
    không touch DB. Cache FIFO 200 trong process để tránh latency lặp.

    Defense angle: differentiate vs ChatGPT — không chỉ chấm điểm mà còn coach
    từng âm theo articulatory phonetics.
    """
    result = await generate_coaching(
        reference_text=payload.reference_text,
        transcription=payload.transcription,
        wrong_words=payload.wrong_words,
        language=payload.language,
    )
    return PronunciationCoachResponse(
        summary=result.summary,
        items=[
            PronunciationCoachItem(
                word=i.word,
                phoneme=i.phoneme,
                heard_as=i.heard_as,
                context=i.context,
                kind=i.kind,
                tongue=i.tongue,
                lips=i.lips,
                airflow=i.airflow,
                tip=i.tip,
            )
            for i in result.items
        ],
    )