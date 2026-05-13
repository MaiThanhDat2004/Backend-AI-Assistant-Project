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

logger = logging.getLogger(__name__)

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


# ==========================================================
# Build prompt - core logic của đề tài
# ==========================================================
def build_system_prompt(
    template_system_prompt: str,
    user_context_prompt: Optional[str],
    response_language: str,
) -> str:
    """
    Ghép prompt cuối cùng từ:
    - template_system_prompt: prompt gốc của template (system định nghĩa)
    - user_context_prompt: phần tùy chỉnh thêm của user cho session (nếu có)
    - response_language: ngôn ngữ phản hồi do user chọn

    Đây là CORE logic của đề tài: input(x=ngôn ngữ, y=ngữ cảnh) → output theo x, y.
    """
    parts = [template_system_prompt.strip()]

    if user_context_prompt and user_context_prompt.strip():
        parts.append(f"\nADDITIONAL USER CONTEXT:\n{user_context_prompt.strip()}")

    parts.append(
        f"\n\nIMPORTANT RULES — FOLLOW STRICTLY:\n"
        f"1. Always respond in language code: {response_language}. "
        f"Never use any other language regardless of what language the user writes in.\n"
        f"2. Stay strictly within the context and purpose described above.\n"
        f"3. If the user's message is outside the scope of your context, "
        f"politely decline (in {response_language}) and redirect them back to the topic.\n"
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
# Entry point chung - tự chọn provider + fallback
# ==========================================================
async def generate_response(
    messages: list[dict],
    template_system_prompt: str,
    user_context_prompt: Optional[str],
    response_language: str,
) -> LLMResult:
    """
    Entry point cho LLM. Tự chọn provider theo config, có fallback nếu lỗi.
    """
    system_prompt = build_system_prompt(
        template_system_prompt=template_system_prompt,
        user_context_prompt=user_context_prompt,
        response_language=response_language,
    )

    primary = settings.LLM_MODE.lower()

    try:
        if primary == "ollama":
            return await chat_with_ollama(messages, system_prompt)
        elif primary == "gemini":
            return await chat_with_gemini(messages, system_prompt)
        else:
            raise ValueError(f"Unknown LLM_MODE: {settings.LLM_MODE}")
    except Exception as e:
        logger.warning(f"Primary LLM ({primary}) failed: {e}")

        # Fallback hai chiều: Ollama → Gemini hoặc Gemini → Ollama
        if settings.LLM_AUTO_FALLBACK:
            if primary == "ollama" and settings.GEMINI_API_KEY:
                logger.info("Falling back to Gemini")
                return await chat_with_gemini(messages, system_prompt)
            elif primary == "gemini":
                logger.info("Falling back to Ollama")
                return await chat_with_ollama(messages, system_prompt)

        raise
