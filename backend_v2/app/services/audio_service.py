"""
Audio Service:
- STT (Speech-to-Text): faster-whisper (phiên bản tối ưu của openai-whisper)
- TTS (Text-to-Speech): gTTS

Lý do dùng faster-whisper thay openai-whisper:
- Cài đặt dễ hơn (không cần build tools, Rust, Visual C++)
- Nhanh hơn 4 lần
- Dùng ít RAM hơn
- Cùng độ chính xác
"""
import logging
import os
import tempfile
from typing import Optional

from faster_whisper import WhisperModel
from gtts import gTTS
from gtts.lang import tts_langs

from app.core.config import settings

logger = logging.getLogger(__name__)


# ==========================================================
# Whisper - load 1 lần, dùng nhiều
# ==========================================================
_whisper_model: Optional[WhisperModel] = None


def get_whisper_model() -> WhisperModel:
    global _whisper_model
    if _whisper_model is None:
        logger.info(f"Loading Whisper model: {settings.WHISPER_MODEL}")
        # device="cpu" và compute_type="int8" để chạy nhanh trên máy không có GPU
        # Nếu có GPU NVIDIA: đổi device="cuda", compute_type="float16"
        _whisper_model = WhisperModel(
            settings.WHISPER_MODEL,
            device="cpu",
            compute_type="int8",
        )
        logger.info("Whisper model loaded")
    return _whisper_model


def warmup_whisper():
    """Gọi lúc startup để tải model trước, tránh request đầu tiên bị chậm."""
    get_whisper_model()


def speech_to_text(
    audio_bytes: bytes,
    filename: str,
    language: Optional[str] = None,
) -> tuple[str, Optional[str]]:
    """
    Chuyển audio thành text bằng faster-whisper.

    :param audio_bytes: nội dung file audio
    :param filename: tên file gốc (để lấy extension)
    :param language: mã ngôn ngữ (en, vi, ja...). Nếu None → tự detect.
    :return: (text, language_detected)
    """
    model = get_whisper_model()
    suffix = os.path.splitext(filename)[-1] or ".mp4"

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
        f.write(audio_bytes)
        tmp_path = f.name

    try:
        # faster-whisper trả về 2 thứ: segments (generator) và info
        segments, info = model.transcribe(
            tmp_path,
            language=language,  # None = auto detect
            beam_size=5,
        )

        # Nối tất cả segment lại thành text hoàn chỉnh
        text = " ".join(segment.text for segment in segments).strip()
        detected_lang = info.language

        return text, detected_lang
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def speech_to_text_with_words(
    audio_bytes: bytes,
    filename: str,
    language: Optional[str] = None,
) -> tuple[str, Optional[str], list[dict]]:
    """
    Như speech_to_text nhưng trả thêm per-word confidence.

    Defense angle: Whisper internal model có phoneme-aware understanding —
    confidence cho từng từ phản ánh độ "rõ" phát âm. Word với probability < 0.7
    flag là "phát âm chưa rõ" — tương đương phoneme-level analysis nhưng KHÔNG
    cần thêm wav2vec2/phonemizer (~1.5GB extra deps).

    :return: (full_text, detected_lang, [{"word", "start", "end", "probability"}])
    """
    model = get_whisper_model()
    suffix = os.path.splitext(filename)[-1] or ".mp4"

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
        f.write(audio_bytes)
        tmp_path = f.name

    try:
        segments, info = model.transcribe(
            tmp_path,
            language=language,
            beam_size=5,
            word_timestamps=True,  # ← unlock per-word timing + probability
        )

        text_parts: list[str] = []
        words: list[dict] = []
        for segment in segments:
            text_parts.append(segment.text)
            if segment.words:
                for w in segment.words:
                    words.append({
                        "word": w.word.strip(),
                        "start": float(w.start),
                        "end": float(w.end),
                        "probability": float(w.probability),
                    })

        return " ".join(text_parts).strip(), info.language, words
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


# ==========================================================
# gTTS
# ==========================================================
_supported_tts_langs: Optional[set] = None


def get_supported_tts_languages() -> set:
    """Lấy danh sách mã ngôn ngữ gTTS hỗ trợ. Cache lại để khỏi gọi lại."""
    global _supported_tts_langs
    if _supported_tts_langs is None:
        _supported_tts_langs = set(tts_langs().keys())
    return _supported_tts_langs


def text_to_speech(text: str, language_code: str, slow: bool = False) -> bytes:
    """
    Chuyển text thành audio MP3 bằng gTTS.
    Validate language_code trước - nếu không hỗ trợ thì raise ValueError.
    """
    supported = get_supported_tts_languages()
    if language_code not in supported:
        raise ValueError(
            f"Language code '{language_code}' is not supported by gTTS. "
            f"Supported: {sorted(supported)[:20]}..."
        )

    tts = gTTS(text=text, lang=language_code, slow=slow)

    with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as f:
        tmp_path = f.name

    try:
        tts.save(tmp_path)
        with open(tmp_path, "rb") as f:
            return f.read()
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)