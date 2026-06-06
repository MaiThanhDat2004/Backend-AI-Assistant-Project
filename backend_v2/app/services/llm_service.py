"""
LLM Service - module suy luận có thể thay thế.

Thiết kế theo nguyên tắc:
- Tách riêng từng provider (Ollama, Gemini) - dễ thêm provider mới
- Trả về kèm metadata (model_used, tokens) để lưu DB phục vụ đánh giá
- Có cơ chế fallback tự động khi provider chính lỗi
"""
import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

import httpx
import google.generativeai as genai

from app.core.config import settings
from app.services.language_detector import detect_language, is_language_match

logger = logging.getLogger(__name__)

# Số lần retry tối đa khi LLM trả output sai ngôn ngữ.
# Giá trị 2 chọn dựa trên trade-off latency vs accuracy:
# - 0 retry: nhanh nhưng ~30-40% sai (đo trên gemma2:2b)
# - 2 retry: chậm hơn 1.5-2x nhưng < 5% sai (số liệu sơ bộ, sẽ đo lại trong Chương 4)
MAX_LANGUAGE_RETRIES = 2

# Cấu hình Gemini lúc khởi động (nếu có API key)
if settings.GEMINI_API_KEY:
    genai.configure(api_key=settings.GEMINI_API_KEY)


# ==========================================================
# Data class chứa kết quả từ LLM (kèm metadata để lưu DB)
# ==========================================================
@dataclass
class LLMResult:
    content: str               # nội dung phản hồi
    model_used: str            # tên model đã trả lời (ví dụ "ollama:gemma2:2b")
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    # Contract enforcement metrics — phục vụ Chương 4 báo cáo
    language_detected: Optional[str] = None       # ngôn ngữ langdetect thấy trong content
    language_retry_count: int = 0                 # số lần phải retry vì output sai ngôn ngữ


# ==========================================================
# Build prompt - core logic của đề tài
# ==========================================================
# Mô tả CEFR level → để LLM hiểu cách điều chỉnh độ phức tạp output
_CEFR_GUIDANCE = {
    "A1": "Use VERY SIMPLE vocabulary (most common 500 words) and short sentences (under 8 words). Like talking to a beginner.",
    "A2": "Use SIMPLE vocabulary (most common 1500 words) and clear short sentences. Beginner-friendly.",
    "B1": "Use INTERMEDIATE vocabulary and moderate-length sentences. Standard learner level.",
    "B2": "Use UPPER-INTERMEDIATE vocabulary, include idioms occasionally. Can introduce nuance.",
    "C1": "Use ADVANCED vocabulary, complex sentence structures, idioms, and abstract concepts freely.",
    "C2": "Use NATIVE-LIKE language, full range of vocabulary, idioms, and stylistic variation.",
}


_LANG_DISPLAY_NAMES = {
    "vi": "Vietnamese", "en": "English", "ja": "Japanese", "ko": "Korean",
    "zh": "Chinese", "fr": "French", "es": "Spanish", "de": "German",
    "it": "Italian", "pt": "Portuguese", "ru": "Russian", "th": "Thai",
    "id": "Indonesian",
}


def _substitute_template_placeholders(text: str, response_language: str) -> str:
    """
    Thay các placeholder dạng [language] trong template's system_prompt
    bằng tên ngôn ngữ thật sự. Tránh AI output literal "[language]" — gặp
    với gemma2:2b vì model nhỏ hay copy nguyên placeholder thay vì hiểu ý.

    Placeholder hỗ trợ:
    - [language]   → "English" / "Japanese" / ... theo response_language
    - {language}   → tương tự
    """
    lang_name = _LANG_DISPLAY_NAMES.get(
        response_language.lower(), response_language.upper()
    )
    return text.replace("[language]", lang_name).replace(
        "{language}", lang_name
    )


def build_system_prompt(
    template_system_prompt: str,
    user_context_prompt: Optional[str],
    response_language: str,
    cefr_level: Optional[str] = None,
) -> str:
    """
    Ghép prompt cuối cùng từ:
    - template_system_prompt: prompt gốc của template (system định nghĩa)
    - user_context_prompt: phần tùy chỉnh thêm của user cho session (nếu có)
    - response_language: ngôn ngữ phản hồi do user chọn
    - cefr_level: A1/A2/B1/B2/C1/C2 — nếu có, LLM sẽ điều chỉnh độ phức tạp

    Đây là CORE logic của đề tài: input(x=ngôn ngữ, y=ngữ cảnh) → output theo x, y.
    """
    # Substitute placeholder [language] / {language} trong template trước khi
    # ghép — tránh AI copy literal placeholder vào output.
    template_clean = _substitute_template_placeholders(
        template_system_prompt.strip(), response_language
    )
    parts = [template_clean]

    if user_context_prompt and user_context_prompt.strip():
        parts.append(f"\nADDITIONAL USER CONTEXT:\n{user_context_prompt.strip()}")

    cefr_line = ""
    if cefr_level and cefr_level.upper() in _CEFR_GUIDANCE:
        guidance = _CEFR_GUIDANCE[cefr_level.upper()]
        cefr_line = (
            f"4. Adapt complexity to CEFR level {cefr_level.upper()}: {guidance}\n"
        )

    parts.append(
        f"\n\nIMPORTANT RULES — FOLLOW STRICTLY:\n"
        f"1. Always respond in language code: {response_language}. "
        f"Never use any other language regardless of what language the user writes in.\n"
        f"2. Stay strictly within the context and purpose described above.\n"
        f"3. If the user's message is outside the scope of your context, "
        f"politely decline (in {response_language}) and redirect them back to the topic.\n"
        f"{cefr_line}"
    )

    return "\n".join(parts)


# ==========================================================
# Provider 1: Ollama
# ==========================================================
async def chat_with_ollama(messages: list[dict], system_prompt: str) -> LLMResult:
    """Gọi Ollama local. Raise exception nếu lỗi (timeout, kết nối...)."""
    payload = {
        "model": settings.OLLAMA_MODEL,
        "messages": [{"role": "system", "content": system_prompt}] + messages,
        "stream": False,
    }
    async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
        response = await client.post(
            f"{settings.OLLAMA_BASE_URL}/api/chat", json=payload
        )
        response.raise_for_status()
        data = response.json()

    return LLMResult(
        content=data["message"]["content"],
        model_used=f"ollama:{settings.OLLAMA_MODEL}",
        prompt_tokens=data.get("prompt_eval_count"),
        completion_tokens=data.get("eval_count"),
    )


async def stream_with_ollama(
    messages: list[dict], system_prompt: str
):
    """
    Streaming version: yield từng token khi Ollama generate.

    Trả về async generator. Mỗi yield là 1 dict:
      {"type": "token", "content": "..."}   — token mới
      {"type": "done",  "content": "...", "model": "...", ...}  — kết thúc
      {"type": "error", "error": "..."}     — có lỗi

    Đây là cốt lõi của P2 — UX giảm perceived latency từ ~3-5s xuống ~200ms
    (thời gian tới token đầu tiên).
    """
    payload = {
        "model": settings.OLLAMA_MODEL,
        "messages": [{"role": "system", "content": system_prompt}] + messages,
        "stream": True,
    }
    full_content = ""
    prompt_tokens = None
    completion_tokens = None

    try:
        async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
            async with client.stream(
                "POST", f"{settings.OLLAMA_BASE_URL}/api/chat", json=payload
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        import json
                        chunk = json.loads(line)
                    except Exception:
                        continue
                    if chunk.get("done"):
                        prompt_tokens = chunk.get("prompt_eval_count")
                        completion_tokens = chunk.get("eval_count")
                        yield {
                            "type": "done",
                            "content": full_content,
                            "model_used": f"ollama:{settings.OLLAMA_MODEL}",
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                        }
                        return
                    token = chunk.get("message", {}).get("content", "")
                    if token:
                        full_content += token
                        yield {"type": "token", "content": token}
    except Exception as e:
        yield {"type": "error", "error": str(e)}


# ==========================================================
# Provider 2: Gemini
# ==========================================================
async def chat_with_gemini(messages: list[dict], system_prompt: str) -> LLMResult:
    """Gọi Gemini cloud. Yêu cầu GEMINI_API_KEY có sẵn."""
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY not configured")

    model = genai.GenerativeModel(
        model_name=settings.GEMINI_MODEL,
        system_instruction=system_prompt,
    )

    history = []
    for msg in messages[:-1]:
        history.append(
            {
                "role": "user" if msg["role"] == "user" else "model",
                "parts": [msg["content"]],
            }
        )

    chat = model.start_chat(history=history)
    # send_message là blocking I/O → chạy trong thread pool để không block event loop
    response = await asyncio.to_thread(chat.send_message, messages[-1]["content"])

    # Lấy thông tin tokens nếu có
    prompt_tokens = None
    completion_tokens = None
    if hasattr(response, "usage_metadata") and response.usage_metadata:
        prompt_tokens = response.usage_metadata.prompt_token_count
        completion_tokens = response.usage_metadata.candidates_token_count

    return LLMResult(
        content=response.text,
        model_used=f"gemini:{settings.GEMINI_MODEL}",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


# ==========================================================
# Provider dispatcher (raw call, không có validation loop)
# ==========================================================
async def _call_provider(
    primary: str,
    messages: list[dict],
    system_prompt: str,
) -> LLMResult:
    """Gọi LLM theo config, có fallback giữa Ollama ↔ Gemini khi exception."""
    try:
        if primary == "ollama":
            return await chat_with_ollama(messages, system_prompt)
        elif primary == "gemini":
            return await chat_with_gemini(messages, system_prompt)
        else:
            raise ValueError(f"Unknown LLM_MODE: {settings.LLM_MODE}")
    except Exception as e:
        logger.warning(f"Primary LLM ({primary}) failed: {e}")
        if settings.LLM_AUTO_FALLBACK:
            if primary == "ollama" and settings.GEMINI_API_KEY:
                logger.info("Falling back to Gemini")
                return await chat_with_gemini(messages, system_prompt)
            elif primary == "gemini":
                logger.info("Falling back to Ollama")
                return await chat_with_ollama(messages, system_prompt)
        raise


# ==========================================================
# Entry point chung - validate ngôn ngữ + retry nếu output sai
# ==========================================================
async def generate_response(
    messages: list[dict],
    template_system_prompt: str,
    user_context_prompt: Optional[str],
    response_language: str,
    cefr_level: Optional[str] = None,
) -> LLMResult:
    """
    Entry point cho LLM với CONTRACT ENFORCEMENT loop.

    Quy trình:
      1. Build system prompt theo (template, context, language, cefr).
      2. Gọi LLM.
      3. Detect ngôn ngữ output.
      4. Nếu khớp `response_language` → trả về.
      5. Nếu KHÔNG khớp → thêm correction message vào history, retry.
         Lặp tối đa MAX_LANGUAGE_RETRIES lần.
      6. Sau retry vẫn sai → trả best-effort, log để phân tích.

    Đây là implementation của hợp đồng (x, y) → output theo đề xuất của giảng viên
    hướng dẫn. Khác với việc chỉ bảo LLM "respond in X" trong system prompt:
    ta CHỨNG MINH (langdetect) output có đúng x không, và ÉP retry khi sai.
    """
    system_prompt = build_system_prompt(
        template_system_prompt=template_system_prompt,
        user_context_prompt=user_context_prompt,
        response_language=response_language,
        cefr_level=cefr_level,
    )
    primary = settings.LLM_MODE.lower()

    # Bắt đầu validation loop
    working_messages = list(messages)
    retry_count = 0
    last_result: Optional[LLMResult] = None

    while retry_count <= MAX_LANGUAGE_RETRIES:
        try:
            result = await _call_provider(primary, working_messages, system_prompt)
        except Exception as e:
            # Nếu retry call thất bại nhưng ta đã có 1 result trước đó → trả về result đó
            # (tránh trường hợp 1 retry lỗi mạng phá huỷ cả request).
            if last_result is not None:
                logger.warning(
                    "Retry %d failed (%s); returning last good result",
                    retry_count, e,
                )
                return last_result
            # Lần gọi đầu tiên đã fail → propagate
            raise

        detected = detect_language(result.content)
        result.language_detected = detected
        result.language_retry_count = retry_count
        last_result = result

        if is_language_match(result.content, response_language):
            return result

        # Output sai ngôn ngữ → thêm correction turn rồi retry
        logger.info(
            "Language drift detected: expected=%s, got=%s (retry %d/%d)",
            response_language, detected, retry_count + 1, MAX_LANGUAGE_RETRIES,
        )
        working_messages = working_messages + [
            {"role": "assistant", "content": result.content},
            {
                "role": "user",
                "content": (
                    f"Your previous response was in '{detected}'. "
                    f"I require the response in language code '{response_language}'. "
                    f"Please rewrite the SAME answer in '{response_language}' only."
                ),
            },
        ]
        retry_count += 1

    # Đã hết retry mà vẫn sai → trả best-effort (last_result) với retry_count = MAX
    logger.warning(
        "Language enforcement gave up after %d retries (expected=%s, last_detected=%s)",
        MAX_LANGUAGE_RETRIES, response_language, last_result.language_detected,
    )
    return last_result


# ==========================================================
# Refusal generator — gọi LLM với mục đích duy nhất là viết refusal
# ==========================================================
async def generate_refusal(
    refusal_prompt: str,
    response_language: str,
) -> LLMResult:
    """
    Gọi LLM để sinh câu refusal lịch sự, đúng ngôn ngữ.

    Khác `generate_response`:
      - Không có template/history context (refusal độc lập)
      - Không có retry loop về ngôn ngữ (refusal đơn giản, ít drift)
      - Vẫn detect ngôn ngữ và lưu metric

    Lý do tách hàm: refusal cần prompt ÉP LLM chỉ viết refusal, không trả lời
    câu hỏi user. Nếu dùng `generate_response`, LLM có thể bị "lừa" trả lời.
    """
    primary = settings.LLM_MODE.lower()
    # System prompt cực kỳ chặt — không cho LLM trả lời câu hỏi user
    system_prompt = (
        f"You are an intent guardrail. Your ONLY job is to write a polite refusal "
        f"in language code '{response_language}'. "
        f"Do NOT answer the user's actual question even if you know the answer."
    )
    messages = [{"role": "user", "content": refusal_prompt}]
    result = await _call_provider(primary, messages, system_prompt)
    result.language_detected = detect_language(result.content)
    result.language_retry_count = 0  # refusal không retry
    return result
