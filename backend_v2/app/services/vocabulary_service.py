"""
Vocabulary service — sinh definition + example tự động bằng LLM.

Phương pháp: gọi LLM với prompt yêu cầu trả JSON {definition, example}.
Parse output, validate ngôn ngữ definition, retry nếu sai.

Cấu trúc trả về:
  {"definition": "...", "example": "..."}
"""
import json
import logging
import re
from typing import Optional

from app.services.llm_service import _call_provider
from app.services.language_detector import detect_language
from app.core.config import settings

logger = logging.getLogger(__name__)

# Map mã ngôn ngữ → tên đầy đủ (LLM hiểu tên đầy đủ tốt hơn mã)
LANGUAGE_NAMES = {
    "vi": "Vietnamese",
    "en": "English",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "fr": "French",
    "es": "Spanish",
    "de": "German",
    "it": "Italian",
    "pt": "Portuguese",
    "ru": "Russian",
    "th": "Thai",
}

MAX_VOCAB_RETRIES = 2


def _lang_name(code: str) -> str:
    return LANGUAGE_NAMES.get(code.lower(), code)


def _extract_json(text: str) -> Optional[dict]:
    """LLM hay wrap JSON trong markdown ```json ... ``` hoặc text khác.
    Tìm cụm {...} đầu tiên và parse."""
    text = re.sub(r"```(?:json)?\s*", "", text).replace("```", "")
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def _build_prompt(word: str, lang_code: str, explain_code: str) -> tuple[str, str]:
    """Build system + user prompt với tên ngôn ngữ đầy đủ."""
    lang_name = _lang_name(lang_code)
    explain_name = _lang_name(explain_code)
    system_prompt = (
        f"You are a language teacher. Explain ONE word for a learner. "
        f"Return ONLY a JSON object with two keys: 'definition' and 'example'.\n"
        f"- 'definition' MUST be written in {explain_name}.\n"
        f"- 'example' MUST be a natural sentence in {lang_name} using the word.\n"
        f"Keep both fields under 200 characters. "
        f"No markdown, no extra text — ONLY the JSON object."
    )
    user_msg = (
        f"Word: \"{word}\" (in {lang_name}). "
        f"Write the definition in {explain_name}, write the example sentence in {lang_name}."
    )
    return system_prompt, user_msg


async def generate_definition_and_example(
    word: str,
    language: str,
    explain_in_language: str = "vi",
) -> dict:
    """
    Gọi LLM sinh {definition, example} cho 1 từ, có validation + retry.

    Cơ chế giống language enforcement của chat: nếu definition trả về không đúng
    ngôn ngữ `explain_in_language` (vd ra Kannada thay vì Vietnamese) → retry
    với prompt correction. Đảm bảo contract: explain_lang → definition output.
    """
    primary = settings.LLM_MODE.lower()
    system_prompt, user_msg = _build_prompt(word, language, explain_in_language)
    messages = [{"role": "user", "content": user_msg}]

    last_definition: Optional[str] = None
    last_example: Optional[str] = None

    for attempt in range(MAX_VOCAB_RETRIES + 1):
        try:
            result = await _call_provider(primary, messages, system_prompt)
        except Exception as e:
            logger.warning("LLM call failed for vocab generation (attempt %d): %s", attempt, e)
            return {"definition": last_definition, "example": last_example}

        parsed = _extract_json(result.content)
        if not parsed:
            logger.warning("Could not parse JSON: %r", result.content[:200])
            last_definition = result.content.strip()[:500] or last_definition
            continue

        definition = str(parsed.get("definition", "")).strip()[:500] or None
        example = str(parsed.get("example", "")).strip()[:500] or None
        last_definition = definition
        last_example = example

        # Validate: definition phải đúng ngôn ngữ explain_in_language
        if definition:
            detected = detect_language(definition)
            if detected is not None and detected != explain_in_language.lower():
                logger.info(
                    "Vocab definition drift: expected=%s, got=%s (attempt %d)",
                    explain_in_language, detected, attempt,
                )
                # Thêm correction turn để retry
                messages = messages + [
                    {"role": "assistant", "content": result.content},
                    {
                        "role": "user",
                        "content": (
                            f"Your definition was written in '{detected}', NOT in {_lang_name(explain_in_language)}. "
                            f"Rewrite the JSON with the definition in {_lang_name(explain_in_language)} ONLY."
                        ),
                    },
                ]
                continue

        # Đúng ngôn ngữ (hoặc uncertain) → trả luôn
        return {"definition": definition, "example": example}

    # Đã hết retry — trả best-effort
    logger.warning("Vocab generation gave up after %d retries for word=%r", MAX_VOCAB_RETRIES, word)
    return {"definition": last_definition, "example": last_example}


async def extract_vocabulary_candidates(
    text: str,
    source_language: str,
    explain_language: str = "vi",
    max_items: int = 5,
) -> list[dict]:
    """
    Gọi LLM trích xuất TỪ VỰNG ĐÁNG HỌC từ 1 đoạn text.

    Khác với generate_definition_and_example (1 từ cụ thể):
    đây là LLM tự CHỌN ra những từ "đáng giá" cho người học từ text → trả list.

    Đóng góp khoa học: feature này KHÔNG có ở ChatGPT. ChatGPT chỉ trả lời,
    không tự đề xuất "từ nào đáng nhớ" cho user.
    """
    source_name = _lang_name(source_language)
    explain_name = _lang_name(explain_language)
    system_prompt = (
        f"You are a vocabulary curator for a language learner. "
        f"Given a text in {source_name}, extract up to {max_items} of the MOST "
        f"VALUABLE words/phrases for the learner — favor: useful collocations, "
        f"intermediate-advanced vocabulary, idioms. SKIP: trivial words "
        f"(the, is, a, you...), proper nouns.\n"
        f"Return ONLY a JSON array. Each item has 3 keys: 'word', 'definition', 'example'.\n"
        f"- 'word' is in {source_name} (extract from the text as-is).\n"
        f"- 'definition' is in {explain_name}, under 100 characters.\n"
        f"- 'example' is a natural sentence in {source_name} using that word, under 120 chars.\n"
        f"No markdown, no extra text — ONLY a JSON array."
    )
    user_msg = (
        f"Text in {source_name}:\n\n{text}\n\n"
        f"Extract up to {max_items} valuable vocabulary items. JSON array only."
    )

    primary = settings.LLM_MODE.lower()
    try:
        result = await _call_provider(
            primary,
            [{"role": "user", "content": user_msg}],
            system_prompt,
        )
    except Exception as e:
        logger.warning("LLM call failed for vocab extraction: %s", e)
        return []

    # Parse JSON array (LLM hay wrap trong markdown)
    text_out = re.sub(r"```(?:json)?\s*", "", result.content).replace("```", "")
    array_match = re.search(r"\[.*\]", text_out, re.DOTALL)
    if not array_match:
        logger.warning("Could not parse JSON array from extract: %r", result.content[:300])
        return []

    try:
        items = json.loads(array_match.group(0))
    except json.JSONDecodeError as e:
        logger.warning("Invalid JSON array: %s", e)
        return []

    if not isinstance(items, list):
        return []

    cleaned = []
    seen_words = set()
    for item in items[:max_items]:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word", "")).strip()
        if not word or word.lower() in seen_words:
            continue
        seen_words.add(word.lower())
        cleaned.append({
            "word": word[:200],
            "definition": str(item.get("definition", "")).strip()[:500] or None,
            "example": str(item.get("example", "")).strip()[:500] or None,
        })
    return cleaned
