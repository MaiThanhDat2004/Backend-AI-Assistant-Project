"""
Language detection cho contract enforcement.

Vai trò trong hệ thống: sau khi LLM trả response, ta cần CHỨNG MINH (đo lường được)
rằng output đúng ngôn ngữ x mà user đã chọn. LLM thô không tự đảm bảo việc này
(đặc biệt model nhỏ như gemma2:2b hay drift sang tiếng Anh).

Cách dùng: detect_language(text) → trả về mã ngôn ngữ chuẩn của hệ thống ("vi", "en", "ja"...).
Trả None nếu không xác định được (text quá ngắn hoặc nhiều ngôn ngữ).
"""
from typing import Optional
import logging

from langdetect import detect, DetectorFactory, LangDetectException

# DetectorFactory.seed=0 → deterministic, cùng input cho cùng output (cần cho test)
DetectorFactory.seed = 0

logger = logging.getLogger(__name__)

# Map mã langdetect → mã hệ thống (xem bảng languages)
# langdetect dùng ISO 639-1 — nói chung khớp với bảng languages của ta,
# nhưng một số case đặc biệt như zh-cn/zh-tw cần map về 'zh'.
_LANG_MAP = {
    "zh-cn": "zh",
    "zh-tw": "zh",
}

# Ngưỡng tối thiểu — text quá ngắn detect không chính xác
_MIN_TEXT_LENGTH = 20


def detect_language(text: str) -> Optional[str]:
    """
    Detect ngôn ngữ của text. Trả None nếu:
    - text quá ngắn (< 20 ký tự "thật")
    - langdetect throw exception (text không có ký tự alphabet)

    Lý do trả None thay vì guess: nếu uncertain, hệ thống quyết định
    "không phạt LLM" — chấp nhận output, log lại để phân tích offline.
    """
    if not text:
        return None
    # Đếm ký tự không phải khoảng trắng (text 5 từ rất ngắn vẫn detect được)
    clean = "".join(c for c in text if not c.isspace())
    if len(clean) < _MIN_TEXT_LENGTH:
        return None
    try:
        code = detect(text).lower()
        return _LANG_MAP.get(code, code)
    except LangDetectException as e:
        logger.debug("langdetect failed: %s", e)
        return None


def is_language_match(text: str, expected_code: str) -> bool:
    """
    Trả True nếu detect language khớp expected_code,
    HOẶC khi không detect được (trường hợp uncertain → không phạt LLM).

    Ý nghĩa cho contract enforcement:
      detect == expected → tuân thủ ✓
      detect == other    → vi phạm ✗ (cần retry)
      detect == None     → uncertain, chấp nhận (avoid false positive)
    """
    detected = detect_language(text)
    if detected is None:
        return True  # uncertain, không phạt
    return detected == expected_code.lower()
