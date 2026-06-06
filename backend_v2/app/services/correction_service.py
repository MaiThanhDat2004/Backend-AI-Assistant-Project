"""
Grammar Correction Service — Layer 4 trong contract enforcement architecture.

Lý do tách Layer riêng (khác Layer 1 langdetect retry):
- Layer 1 ép AI trả lời ĐÚNG ngôn ngữ user chọn (response_language)
- Layer 4 chấm câu USER, output structured diff (strikethrough + highlight)

Khác ChatGPT (defense angle):
- ChatGPT có thể explain lỗi qua markdown tự do, FE không render diff chính xác
- Em ép LLM trả JSON strict → FE render visualization từng segment (keep / remove / add)

Pipeline:
  user_text + lang → skip rules → cache lookup → LLM extract JSON → cache + persist DB

Skip rules (giảm cost):
  - text < 3 từ (vd "OK", "Yes" → không có gì để sửa)
  - langdetect(text) != lang (user gõ tiếng Việt khi học tiếng Anh → bỏ qua)

Cache: FIFO 500 entries theo (text[:200], lang). Pattern tái dùng từ
intent_classifier._JUDGE_CACHE để đồng nhất.

LLM call: gemma2:2b qua chat_with_ollama, system prompt strict JSON.
Parse robust với fallback {"has_error": false} nếu LLM trả format sai.
"""
from __future__ import annotations

import json
import logging
import re

from app.services.llm_service import chat_with_ollama
from app.services.language_detector import detect_language

logger = logging.getLogger(__name__)

# Cache FIFO theo pattern intent_classifier
_CORRECTION_CACHE: dict[tuple[str, str], dict] = {}
_CACHE_MAX = 500

# Mã ngôn ngữ → tên đầy đủ cho system prompt
_LANG_NAMES = {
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

_SYSTEM_PROMPT_TEMPLATE = """You are a {lang_name} tutor. Given a USER sentence and the AI assistant's last response, do TWO tasks:

(1) Grammar correction of the USER sentence — BE STRICT:
- Flag has_error=true for ANY of these (even if the sentence is "understandable"):
  * Wrong verb form (e.g. "want you talking" → "want you to talk")
  * Wrong word order (e.g. "story an ghost" → "ghost story")
  * Wrong article (a/an/the) or missing article
  * Missing capitalization at sentence start ("i" → "I")
  * Subject-verb agreement (he go → he goes)
  * Wrong tense
  * Awkward/unnatural phrasing a native speaker wouldn't use
  * Typos or missing punctuation if it changes meaning
- Only set has_error=false if the sentence is FULLY correct AND sounds natural — when in doubt, set true and correct it
- Do NOT skip "small" errors just because intent is clear — learner needs feedback on every mistake

(2) Generate 3 SHORT messages the USER could SEND NEXT to the AI to continue the conversation, in {lang_name}.

Hard rules:
- Each suggestion is something USER asks/says TO the AI — it must invite an AI response (question, request, follow-up)
- The 3 must be 3 DIFFERENT directions/angles. Not paraphrases of one idea. Not variations of the corrected sentence.
- Each: 4-12 words, natural conversational, in {lang_name}
- INFER the topic from the AI's last reply and generate suggestions appropriate to THAT topic — be it ordering food, seeing a doctor, a job interview, vocabulary learning, grammar questions, travel, shopping, telling stories, news, hobbies, or anything else
- If the AI explained something (grammar/vocab/concept), good directions are: ask for examples, ask about exceptions, ask for a quiz, ask the opposite, ask deeper
- If the AI played a role (waiter/doctor/interviewer/etc.), good directions are: ask the role natural follow-ups, change subject within the scenario, ask for recommendation
- If the AI told a story or fact, good directions are: ask why/when/who, ask for more, ask related

DO NOT include the corrected version verbatim. The corrected version is for the CARD; suggestions are for ADVANCING the conversation in a NEW direction.

Return ONLY valid JSON, no markdown fences, no extra text:
{{
  "has_error": <true|false>,
  "wrong":     "<original USER sentence verbatim>",
  "corrected": "<fixed natural version, or same as wrong if no error>",
  "diff": [<segments>],
  "explanation": "<one short Vietnamese sentence explaining WHY, max 100 chars; empty string if no error>",
  "next_suggestions": ["<utterance 1>", "<utterance 2>", "<utterance 3>"]
}}

Each segment in "diff" is: {{"type": "<keep|remove|add>", "text": "<word(s) or punctuation>"}}
Rules for diff:
- Concatenating segments where type ∈ [keep, remove] must reconstruct EXACTLY "wrong"
- Concatenating segments where type ∈ [keep, add] must reconstruct EXACTLY "corrected"
- Preserve spaces inside each segment
- Keep diff segments small (1-3 words each) for readable visualization
- If has_error=false: diff=[]

Explanation in Vietnamese, focus on WHY (rule/idiom/naturalness).

EXAMPLE 1 — tutoring/grammar (no role-play):
USER said: "What is difference between a and an"
AI replied: "We use 'a' before consonant sounds and 'an' before vowel sounds. Example: a car, an apple."

OUTPUT — 3 DIFFERENT learning directions, not repeating the question:
{{"has_error": true, "wrong": "What is difference between a and an", "corrected": "What is the difference between 'a' and 'an'?", "diff": [{{"type": "keep", "text": "What is"}}, {{"type": "add", "text": " the"}}, {{"type": "keep", "text": " difference between"}}, {{"type": "add", "text": " 'a' and 'an'?"}}, {{"type": "remove", "text": " a and an"}}], "explanation": "Thiếu mạo từ 'the' và dấu ngoặc kép quanh ví dụ.", "next_suggestions": ["Can you give me more examples?", "What about words starting with 'h'?", "Quiz me with 5 questions, please."]}}

EXAMPLE 2 — role-play scenario (any topic):
USER said: "I would like to apply for the marketing position"
AI replied: "Great! Could you tell me about your relevant experience?"

OUTPUT — different conversation moves (not all about marketing experience):
{{"has_error": false, "wrong": "I would like to apply for the marketing position", "corrected": "I would like to apply for the marketing position", "diff": [], "explanation": "", "next_suggestions": ["I have three years in digital marketing.", "What are the main responsibilities of this role?", "Can you tell me about the team I'd join?"]}}"""


def _strip_code_fences(text: str) -> str:
    """LLM hay wrap JSON trong ```json ... ``` — strip để parse được."""
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```\w*\s*\n?", "", t)
        t = re.sub(r"\n?```\s*$", "", t)
    return t.strip()


def _clean_suggestions(raw, max_count: int = 3) -> list[str]:
    """Validate + sanitize next_suggestions list."""
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for s in raw:
        if isinstance(s, str):
            s = s.strip()
            if s and len(s) <= 120:
                out.append(s)
        if len(out) >= max_count:
            break
    return out


def _validate(parsed: dict, original_text: str) -> dict:
    """
    Validate structure + fallback an toàn. Trả về dict đảm bảo có đủ keys.

    Nếu parsed thiếu key/type sai → trả {has_error: false, suggestions: [...]}
    (an toàn, không hiện card sai cho user). Suggestions vẫn được giữ nếu valid.
    """
    suggestions = _clean_suggestions(parsed.get("next_suggestions") if isinstance(parsed, dict) else None)

    if not isinstance(parsed, dict):
        return _no_error(original_text, suggestions)
    if "has_error" not in parsed or not isinstance(parsed["has_error"], bool):
        return _no_error(original_text, suggestions)
    # Nếu has_error=False thì các field khác có thể rỗng — OK
    if parsed["has_error"] is False:
        return {
            "has_error": False,
            "wrong": parsed.get("wrong", original_text),
            "corrected": parsed.get("corrected", original_text),
            "diff": [],
            "explanation": parsed.get("explanation", ""),
            "next_suggestions": suggestions,
        }
    # has_error=True → cần các field hợp lệ
    wrong = parsed.get("wrong", "")
    corrected = parsed.get("corrected", "")
    diff = parsed.get("diff", [])
    explanation = parsed.get("explanation", "")
    if not isinstance(wrong, str) or not isinstance(corrected, str):
        return _no_error(original_text, suggestions)
    if not isinstance(diff, list):
        diff = []
    # Validate từng segment
    clean_diff = []
    for seg in diff:
        if not isinstance(seg, dict):
            continue
        t = seg.get("type")
        text = seg.get("text", "")
        if t not in ("keep", "remove", "add"):
            continue
        if not isinstance(text, str):
            continue
        clean_diff.append({"type": t, "text": text})
    if not clean_diff:
        # Có claim error nhưng không có diff — degrade về plain compare
        clean_diff = [
            {"type": "remove", "text": wrong},
            {"type": "add", "text": corrected},
        ]
    return {
        "has_error": True,
        "wrong": wrong,
        "corrected": corrected,
        "diff": clean_diff,
        "explanation": explanation if isinstance(explanation, str) else "",
        "next_suggestions": suggestions,
    }


def _no_error(text: str, suggestions: list[str] | None = None) -> dict:
    return {
        "has_error": False,
        "wrong": text,
        "corrected": text,
        "diff": [],
        "explanation": "",
        "next_suggestions": suggestions or [],
    }


async def get_correction(
    user_text: str,
    language_code: str,
    ai_text: str | None = None,
) -> dict:
    """
    Public entry point. Trả về dict structured correction + next_suggestions.

    Always returns valid dict — never raises. Fallback no-error nếu LLM fail.

    Args:
      user_text: câu USER vừa gửi (chấm grammar)
      language_code: ngôn ngữ session (vd 'en', 'ja')
      ai_text: câu AI trả lời gần nhất (context cho next_suggestions).
               Nếu None → suggestions vẫn được gen nhưng generic hơn.
    """
    text = user_text.strip()

    # Skip rule 1: quá ngắn — vẫn return có thể có suggestions nếu có ai_text
    # nhưng skip LLM correction call để tiết kiệm
    words = text.split()
    if len(words) < 3:
        return _no_error(text)

    # Skip rule 2: ngôn ngữ không khớp (user gõ tiếng Việt khi response_language=en)
    try:
        detected = detect_language(text)
        if detected and detected != language_code:
            logger.debug(
                "correction skipped: detected=%s != session=%s",
                detected,
                language_code,
            )
            return _no_error(text)
    except Exception as e:
        logger.debug("langdetect failed for correction: %s", e)
        # Tiếp tục chấm dù detect fail

    # Cache lookup — key gồm cả ai_text hash để suggestions match context
    ai_hash = (ai_text or "")[:100]
    cache_key = (f"{text[:200]}|{ai_hash}", language_code)
    if cache_key in _CORRECTION_CACHE:
        logger.debug("correction cache hit for text=%r", text[:50])
        return _CORRECTION_CACHE[cache_key]

    # LLM call — gồm cả USER msg + AI msg context
    lang_name = _LANG_NAMES.get(language_code, language_code.upper())
    system_prompt = _SYSTEM_PROMPT_TEMPLATE.format(lang_name=lang_name)
    user_prompt = f"USER said: {text}"
    if ai_text:
        user_prompt += f"\nAI replied: {ai_text[:500]}"
    try:
        result = await chat_with_ollama(
            messages=[{"role": "user", "content": user_prompt}],
            system_prompt=system_prompt,
        )
    except Exception as e:
        logger.warning("correction LLM call failed: %s", e)
        return _no_error(text)

    # Parse JSON robust
    raw = _strip_code_fences(result.content)
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as e:
        logger.warning(
            "correction JSON parse failed (text=%r): %s\nraw=%r",
            text[:50],
            e,
            raw[:200],
        )
        return _no_error(text)

    validated = _validate(parsed, text)

    # Cache + FIFO evict
    if len(_CORRECTION_CACHE) >= _CACHE_MAX:
        _CORRECTION_CACHE.pop(next(iter(_CORRECTION_CACHE)))
    _CORRECTION_CACHE[cache_key] = validated

    return validated
