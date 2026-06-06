"""
Chat router - core của hệ thống.

Cải tiến so với phiên bản cũ:
- Build prompt đúng cách: lấy template.system_prompt + session.context_prompt (nếu có)
  thay vì copy system_prompt vào context_prompt (tránh trùng lặp dữ liệu)
- Lưu model_used vào messages
- Lưu error_message và token_count vào logs
- Transaction-safe: chỉ commit user_message khi cả flow thành công
- Pagination cho danh sách messages
"""
import json
import time
import logging
import uuid as uuid_lib
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session as DBSession

from app.core.database import get_db
from app.core.config import settings
from app.core.security import get_current_user
from app.models.session import Session
from app.models.template import Template
from app.models.message import Message
from app.models.log import Log
from app.models.user import User
from app.schemas.chat import (
    ChatRequest, ChatResponse, MessageResponse, CorrectionResponse,
)
from app.services.llm_service import (
    generate_response, generate_refusal,
    stream_with_ollama, build_system_prompt,
)
from app.services.intent_classifier import (
    classify_intent_smart, build_refusal_prompt,
)
from app.services.correction_service import get_correction
from app.services.language_detector import detect_language
from app.services.embedding_service import embed_text
from app.services.memory_service import (
    retrieve_relevant_memory, format_memory_block,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["Chat"])


def _msg_to_response(m: Message) -> MessageResponse:
    return MessageResponse(
        id=str(m.id),
        session_id=str(m.session_id),
        role=m.role,
        content=m.content,
        input_type=m.input_type,
        audio_url=m.audio_url,
        model_used=m.model_used,
        token_count=m.token_count,
        language_detected=m.language_detected,
        language_retry_count=m.language_retry_count or 0,
        refusal_reason=m.refusal_reason,
        created_at=m.created_at,
    )


@router.post("/", response_model=ChatResponse)
async def send_message(
    body: ChatRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Gửi tin nhắn và nhận phản hồi từ LLM.

    Flow:
    1. Validate session thuộc về user
    2. Build prompt từ template + context_prompt + response_language
    3. Lấy lịch sử N messages gần nhất
    4. Gọi LLM (Ollama/Gemini, có fallback)
    5. Lưu user_message + assistant_message + log (atomic)
    """
    # ==========================================================
    # 1. Validate session
    # ==========================================================
    session = (
        db.query(Session)
        .filter(Session.id == body.session_id, Session.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.is_archived:
        raise HTTPException(
            status_code=400, detail="Cannot send message to archived session"
        )

    # ==========================================================
    # 2. Lấy template system_prompt (nếu có template)
    # ==========================================================
    template: Template | None = None
    if session.template_id:
        template = (
            db.query(Template).filter(Template.id == session.template_id).first()
        )

    if template is not None:
        template_system_prompt = template.system_prompt
    else:
        # Fallback: session không có template hoặc template đã bị xóa
        template_system_prompt = (
            "You are a helpful language learning assistant. "
            "Help the user with language-related questions."
        )

    # ==========================================================
    # 2b. Intent classification — 2-tier (rule + LLM-as-judge fallback)
    # ==========================================================
    intent = await classify_intent_smart(
        user_query=body.content,
        template_out_of_scope_examples=(
            template.out_of_scope_examples if template else None
        ),
        template_name=template.name if template else None,
        template_system_prompt=template_system_prompt,
        template_id=str(template.id) if template else None,
        use_llm_judge=True,
    )
    logger.info(
        "Intent classification: in_scope=%s, confidence=%.2f, method=%s, reason=%s",
        intent.is_in_scope, intent.confidence, intent.method, intent.reason,
    )

    # ==========================================================
    # 3. Lấy lịch sử chat (N messages gần nhất)
    # ==========================================================
    history = (
        db.query(Message)
        .filter(Message.session_id == session.id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(settings.CHAT_HISTORY_LIMIT)
        .all()
    )
    history.reverse()  # đảo lại thành tăng dần

    messages_for_llm = [{"role": m.role, "content": m.content} for m in history]
    messages_for_llm.append({"role": "user", "content": body.content})

    # ==========================================================
    # 3b. Vector memory — retrieve message cũ tương tự (cross-session)
    # Inject vào context_prompt để LLM tham khảo. Bỏ qua nếu off-scope
    # (refusal không cần memory).
    # ==========================================================
    query_embedding: list[float] | None = None
    memory_block = ""
    if intent.is_in_scope:
        query_embedding = await embed_text(body.content)
        if query_embedding:
            relevant = retrieve_relevant_memory(
                db=db,
                user_id=current_user.id,
                query_embedding=query_embedding,
                current_session_id=session.id,
            )
            memory_block = format_memory_block(relevant)
            if memory_block:
                logger.info(
                    "Memory: retrieved %d past messages for user=%s",
                    len(relevant), current_user.id,
                )

    # Inject memory_block vào user_context_prompt (giữ nguyên context_prompt cũ)
    enriched_context = session.context_prompt or ""
    if memory_block:
        enriched_context = (
            (enriched_context + "\n\n" if enriched_context else "")
            + memory_block
        )

    # ==========================================================
    # 4. Gọi LLM — refusal nếu off-scope, response bình thường nếu in-scope
    # ==========================================================
    start = time.time()
    llm_result = None
    error_msg = None
    refusal_reason: str | None = None

    try:
        if not intent.is_in_scope:
            # Off-scope: ép LLM viết refusal đúng ngôn ngữ, KHÔNG cho trả lời câu hỏi
            refusal_prompt = build_refusal_prompt(
                user_query=body.content,
                template_name=template.name if template else "Language Assistant",
                response_language=session.response_language,
            )
            llm_result = await generate_refusal(
                refusal_prompt=refusal_prompt,
                response_language=session.response_language,
            )
            refusal_reason = "off_scope"
        else:
            llm_result = await generate_response(
                messages=messages_for_llm,
                template_system_prompt=template_system_prompt,
                user_context_prompt=enriched_context or None,
                response_language=session.response_language,
                cefr_level=template.cefr_level if template else None,
            )
    except Exception as e:
        error_msg = str(e)
        logger.exception("LLM call failed")

    elapsed_ms = (time.time() - start) * 1000

    # ==========================================================
    # 5. Ghi log (luôn ghi, dù thành công hay thất bại)
    # ==========================================================
    log = Log(
        user_id=current_user.id,
        session_id=session.id,
        action_type="chat",
        model_used=llm_result.model_used if llm_result else None,
        response_time_ms=round(elapsed_ms, 2),
        prompt_tokens=llm_result.prompt_tokens if llm_result else None,
        completion_tokens=llm_result.completion_tokens if llm_result else None,
        success=llm_result is not None,
        error_message=error_msg,
    )
    db.add(log)

    if not llm_result:
        # Nếu LLM lỗi: vẫn lưu log, nhưng KHÔNG lưu message → user thấy lỗi và có thể retry
        db.commit()
        raise HTTPException(status_code=502, detail=f"LLM error: {error_msg}")

    # ==========================================================
    # 6. Lưu cả 2 messages cùng lúc (atomic)
    # User message dùng lại query_embedding đã tính ở bước 3b (đỡ gọi lại).
    # Assistant message embed sync ở đây — chấp nhận thêm ~100ms latency.
    # ==========================================================
    user_msg = Message(
        session_id=session.id,
        role="user",
        content=body.content,
        input_type=body.input_type,
        audio_url=body.audio_url,
        embedding=query_embedding,
    )
    db.add(user_msg)
    db.flush()  # để có user_msg.id mà chưa commit

    assistant_embedding = await embed_text(llm_result.content)
    ai_msg = Message(
        session_id=session.id,
        role="assistant",
        content=llm_result.content,
        input_type="text",
        model_used=llm_result.model_used,
        token_count=(
            (llm_result.completion_tokens or 0) if llm_result.completion_tokens else None
        ),
        language_detected=llm_result.language_detected,
        language_retry_count=llm_result.language_retry_count,
        refusal_reason=refusal_reason,
        embedding=assistant_embedding,
    )
    db.add(ai_msg)
    db.flush()

    # Update message_id của log để có thể join
    log.message_id = ai_msg.id

    db.commit()
    db.refresh(user_msg)
    db.refresh(ai_msg)

    # Tự động đặt title cho session nếu là tin nhắn đầu
    if not history and session.title is None:
        session.title = body.content[:50] + ("..." if len(body.content) > 50 else "")
        db.commit()

    return ChatResponse(
        user_message=_msg_to_response(user_msg),
        assistant_message=_msg_to_response(ai_msg),
        response_time_ms=round(elapsed_ms, 2),
        model_used=llm_result.model_used,
    )


@router.get("/{session_id}/messages", response_model=list[MessageResponse])
def get_messages(
    session_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """Lấy lịch sử messages của một session, có pagination"""
    session = (
        db.query(Session)
        .filter(Session.id == session_id, Session.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    messages = (
        db.query(Message)
        .filter(Message.session_id == session_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(limit)
        .offset(offset)
        .all()
    )

    return [_msg_to_response(m) for m in messages]


# ==========================================================
# STREAMING ENDPOINT — SSE (Server-Sent Events)
# Đóng góp P2: giảm perceived latency, response render token-by-token.
# Format mỗi line: "data: {json}\n\n"
# Event types:
#   "intent"   → kết quả classifier, dùng để hiển thị badge "Off-scope" sớm
#   "token"    → token mới từ LLM
#   "done"     → kết thúc, kèm message_id của user_message + assistant_message
#   "error"    → có lỗi
# ==========================================================
@router.post("/stream")
async def send_message_stream(
    body: ChatRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Stream LLM response token-by-token qua SSE.

    LƯU Ý: streaming version có một số trade-off:
    - KHÔNG có language retry loop (vì stream đã commit token, không undo được)
    - Vẫn có intent classification trước khi stream
    - Nếu off-scope → KHÔNG stream, trả luôn refusal (non-stream)
    - Language validation chỉ chạy sau khi stream xong (post-hoc, lưu DB)
    """
    # 1-2. Validate session + load template (giống endpoint non-stream)
    session = (
        db.query(Session)
        .filter(Session.id == body.session_id, Session.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.is_archived:
        raise HTTPException(status_code=400, detail="Cannot send to archived session")

    template = None
    if session.template_id:
        template = db.query(Template).filter(Template.id == session.template_id).first()
    template_system_prompt = (
        template.system_prompt if template
        else "You are a helpful language learning assistant."
    )

    # Intent classification
    intent = await classify_intent_smart(
        user_query=body.content,
        template_out_of_scope_examples=template.out_of_scope_examples if template else None,
        template_name=template.name if template else None,
        template_system_prompt=template_system_prompt,
        template_id=str(template.id) if template else None,
        use_llm_judge=True,
    )

    # History
    history = (
        db.query(Message)
        .filter(Message.session_id == session.id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(settings.CHAT_HISTORY_LIMIT)
        .all()
    )
    history.reverse()
    messages_for_llm = [{"role": m.role, "content": m.content} for m in history]
    messages_for_llm.append({"role": "user", "content": body.content})

    # Vector memory retrieve (giống endpoint non-stream)
    query_embedding: list[float] | None = None
    memory_block = ""
    if intent.is_in_scope:
        query_embedding = await embed_text(body.content)
        if query_embedding:
            relevant = retrieve_relevant_memory(
                db=db,
                user_id=current_user.id,
                query_embedding=query_embedding,
                current_session_id=session.id,
            )
            memory_block = format_memory_block(relevant)
    enriched_context = session.context_prompt or ""
    if memory_block:
        enriched_context = (
            (enriched_context + "\n\n" if enriched_context else "")
            + memory_block
        )

    async def event_generator():
        # Báo intent trước để client biết sớm
        yield f"data: {json.dumps({'type': 'intent', 'in_scope': intent.is_in_scope, 'method': intent.method, 'reason': intent.reason})}\n\n"

        full_content = ""
        model_used = None
        prompt_tokens = None
        completion_tokens = None
        refusal_reason = None
        start = time.time()

        try:
            if not intent.is_in_scope:
                # Off-scope → generate refusal (non-stream) rồi gửi 1 lần
                refusal_prompt = build_refusal_prompt(
                    user_query=body.content,
                    template_name=template.name if template else "Language Assistant",
                    response_language=session.response_language,
                )
                refusal_result = await generate_refusal(
                    refusal_prompt=refusal_prompt,
                    response_language=session.response_language,
                )
                full_content = refusal_result.content
                model_used = refusal_result.model_used
                prompt_tokens = refusal_result.prompt_tokens
                completion_tokens = refusal_result.completion_tokens
                refusal_reason = "off_scope"
                # Gửi nguyên cái refusal làm 1 token chunk
                yield f"data: {json.dumps({'type': 'token', 'content': full_content})}\n\n"
            else:
                # In-scope → stream từng token (enriched_context có memory_block)
                system_prompt = build_system_prompt(
                    template_system_prompt=template_system_prompt,
                    user_context_prompt=enriched_context or None,
                    response_language=session.response_language,
                    cefr_level=template.cefr_level if template else None,
                )
                async for chunk in stream_with_ollama(messages_for_llm, system_prompt):
                    if chunk["type"] == "token":
                        full_content += chunk["content"]
                        yield f"data: {json.dumps({'type': 'token', 'content': chunk['content']})}\n\n"
                    elif chunk["type"] == "done":
                        model_used = chunk["model_used"]
                        prompt_tokens = chunk.get("prompt_tokens")
                        completion_tokens = chunk.get("completion_tokens")
                    elif chunk["type"] == "error":
                        yield f"data: {json.dumps({'type': 'error', 'error': chunk['error']})}\n\n"
                        return

            elapsed_ms = (time.time() - start) * 1000

            # Lưu vào DB sau khi stream xong (embed assistant message)
            user_msg = Message(
                session_id=session.id,
                role="user",
                content=body.content,
                input_type=body.input_type,
                audio_url=body.audio_url,
                embedding=query_embedding,
            )
            db.add(user_msg)
            db.flush()

            assistant_embedding = await embed_text(full_content)
            ai_msg = Message(
                session_id=session.id,
                role="assistant",
                content=full_content,
                input_type="text",
                model_used=model_used,
                token_count=completion_tokens,
                language_detected=detect_language(full_content),
                language_retry_count=0,  # stream không có retry loop
                refusal_reason=refusal_reason,
                embedding=assistant_embedding,
            )
            db.add(ai_msg)
            db.flush()

            log = Log(
                user_id=current_user.id,
                session_id=session.id,
                message_id=ai_msg.id,
                action_type="chat_stream",
                model_used=model_used,
                response_time_ms=round(elapsed_ms, 2),
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                success=True,
            )
            db.add(log)

            # Auto-title (giống endpoint non-stream)
            if not history and session.title is None:
                session.title = body.content[:50] + ("..." if len(body.content) > 50 else "")

            db.commit()

            # Gửi event "done" với message IDs
            yield f"data: {json.dumps({'type': 'done', 'user_message_id': str(user_msg.id), 'assistant_message_id': str(ai_msg.id), 'response_time_ms': round(elapsed_ms, 2), 'model_used': model_used})}\n\n"
        except Exception as e:
            logger.exception("Stream failed")
            yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # disable nginx buffering nếu sau này có
        },
    )


# ============================================================
# Layer 4 — Grammar Correction endpoint
# ============================================================
# Frontend gọi sau khi AI streaming xong với user_message_id để extract
# structured correction. Lazy load (không block chat flow), cache 2 tầng:
# (1) in-memory FIFO 500 trong correction_service
# (2) DB column messages.correction_json — persist qua restart, không
#     re-compute khi user load lại history.

@router.post("/correction/{message_id}", response_model=CorrectionResponse)
async def get_message_correction(
    message_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Lấy hoặc compute structured grammar correction cho 1 user message.

    Flow:
      1. Validate message tồn tại + role='user' + thuộc session của user
      2. Nếu messages.correction_json đã có → trả ngay (cache DB)
      3. Gọi correction_service.get_correction() → LLM thứ 2 extract
      4. Persist vào messages.correction_json
      5. Trả về CorrectionResponse

    Trả {has_error: false, ...} nếu:
      - Câu user quá ngắn (<3 từ)
      - Ngôn ngữ user gõ ≠ session.response_language
      - LLM fail / JSON parse fail (fallback an toàn)
    """
    try:
        msg_uuid = uuid_lib.UUID(message_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid message_id")

    msg: Message | None = (
        db.query(Message).filter(Message.id == msg_uuid).first()
    )
    if msg is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if msg.role != "user":
        raise HTTPException(
            status_code=400,
            detail="Correction chỉ áp dụng cho user message",
        )

    # Check ownership qua session
    session = (
        db.query(Session)
        .filter(
            Session.id == msg.session_id,
            Session.user_id == current_user.id,
        )
        .first()
    )
    if session is None:
        raise HTTPException(status_code=403, detail="Forbidden")

    # Cache DB: nếu đã có thì trả ngay
    if msg.correction_json:
        try:
            cached = json.loads(msg.correction_json)
            # Backward compat: row cũ có thể chưa có next_suggestions
            cached.setdefault("next_suggestions", [])
            return CorrectionResponse(**cached)
        except Exception as e:
            logger.warning(
                "Stored correction_json invalid for msg %s: %s",
                message_id,
                e,
            )
            # Fall through để re-compute

    # Tìm AI response kế tiếp trong cùng session để pass context vào LLM —
    # giúp generate next_suggestions phù hợp (vd nếu AI hỏi "What kind of
    # coffee?" thì suggestion sẽ là "I'd like a latte", "Espresso please"...)
    ai_msg = (
        db.query(Message)
        .filter(
            Message.session_id == msg.session_id,
            Message.created_at >= msg.created_at,
            Message.role == "assistant",
        )
        .order_by(Message.created_at)
        .first()
    )

    # Compute mới
    correction = await get_correction(
        user_text=msg.content,
        language_code=session.response_language or "en",
        ai_text=ai_msg.content if ai_msg else None,
    )

    # Persist
    try:
        msg.correction_json = json.dumps(correction, ensure_ascii=False)
        db.commit()
    except Exception as e:
        logger.warning("Failed to persist correction_json: %s", e)
        db.rollback()

    return CorrectionResponse(**correction)
