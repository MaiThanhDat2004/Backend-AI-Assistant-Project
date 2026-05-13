import asyncio
import time
import logging
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import Response
from sqlalchemy.orm import Session as DBSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.models.log import Log
from app.schemas.audio import STTResponse, TTSRequest
from app.services.audio_service import speech_to_text, text_to_speech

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