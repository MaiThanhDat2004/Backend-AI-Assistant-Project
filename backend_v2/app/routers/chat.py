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
import time
import logging
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DBSession

from app.core.database import get_db
from app.core.config import settings
from app.core.security import get_current_user
from app.models.session import Session
from app.models.template import Template
from app.models.message import Message
from app.models.log import Log
from app.models.user import User
from app.schemas.chat import ChatRequest, ChatResponse, MessageResponse
from app.services.llm_service import generate_response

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
    if session.template_id:
        template = (
            db.query(Template).filter(Template.id == session.template_id).first()
        )
        template_system_prompt = (
            template.system_prompt
            if template
            else "You are a helpful language learning assistant."
        )
    else:
        # Fallback: nếu session không có template, dùng prompt mặc định
        template_system_prompt = (
            "You are a helpful language learning assistant. "
            "Help the user with language-related questions."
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
    # 4. Gọi LLM
    # ==========================================================
    start = time.time()
    llm_result = None
    error_msg = None

    try:
        llm_result = await generate_response(
            messages=messages_for_llm,
            template_system_prompt=template_system_prompt,
            user_context_prompt=session.context_prompt,
            response_language=session.response_language,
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
    # ==========================================================
    user_msg = Message(
        session_id=session.id,
        role="user",
        content=body.content,
        input_type=body.input_type,
        audio_url=body.audio_url,
    )
    db.add(user_msg)
    db.flush()  # để có user_msg.id mà chưa commit

    ai_msg = Message(
        session_id=session.id,
        role="assistant",
        content=llm_result.content,
        input_type="text",
        model_used=llm_result.model_used,
        token_count=(
            (llm_result.completion_tokens or 0) if llm_result.completion_tokens else None
        ),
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
