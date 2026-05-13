from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.session import Session
from app.models.template import Template
from app.models.message import Message
from app.models.language import Language
from app.models.user import User
from app.schemas.session import (
    CreateSessionRequest,
    UpdateSessionRequest,
    SessionResponse,
)

router = APIRouter(prefix="/sessions", tags=["Sessions"])


def _build_response(session: Session, message_count: int = 0) -> SessionResponse:
    return SessionResponse(
        id=str(session.id),
        user_id=str(session.user_id),
        template_id=str(session.template_id) if session.template_id else None,
        title=session.title,
        response_language=session.response_language,
        context_prompt=session.context_prompt,
        is_archived=session.is_archived,
        created_at=session.created_at,
        updated_at=session.updated_at,
        message_count=message_count,
    )


@router.post("/", response_model=SessionResponse, status_code=201)
def create_session(
    body: CreateSessionRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Tạo session mới.
    LƯU Ý: context_prompt chỉ lưu phần TÙY CHỈNH thêm của user.
    System prompt gốc của template sẽ được lấy ra khi gọi LLM (không lặp lại).
    """
    # Validate language code
    lang = (
        db.query(Language)
        .filter(Language.code == body.response_language, Language.is_active.is_(True))
        .first()
    )
    if not lang:
        raise HTTPException(
            status_code=400,
            detail=f"Language '{body.response_language}' is not supported or inactive",
        )

    # Validate template (nếu có) - phải là template hệ thống hoặc của chính user
    if body.template_id:
        template = db.query(Template).filter(Template.id == body.template_id).first()
        if not template:
            raise HTTPException(status_code=404, detail="Template not found")
        if not template.is_system and template.created_by != current_user.id:
            raise HTTPException(status_code=403, detail="Cannot use this template")

    session = Session(
        user_id=current_user.id,
        template_id=body.template_id,
        title=body.title or None,
        response_language=body.response_language,
        context_prompt=body.context_prompt,  # chỉ lưu phần custom, có thể NULL
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    return _build_response(session, message_count=0)


@router.get("/", response_model=list[SessionResponse])
def list_sessions(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    include_archived: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    query = db.query(Session).filter(Session.user_id == current_user.id)
    if not include_archived:
        query = query.filter(Session.is_archived.is_(False))

    sessions = (
        query.order_by(Session.created_at.desc()).limit(limit).offset(offset).all()
    )

    if not sessions:
        return []

    # Đếm message cho mỗi session bằng 1 query duy nhất (tránh N+1)
    session_ids = [s.id for s in sessions]
    counts = dict(
        db.query(Message.session_id, func.count(Message.id))
        .filter(Message.session_id.in_(session_ids))
        .group_by(Message.session_id)
        .all()
    )

    return [_build_response(s, message_count=counts.get(s.id, 0)) for s in sessions]


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(
    session_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = (
        db.query(Session)
        .filter(Session.id == session_id, Session.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    count = (
        db.query(func.count(Message.id))
        .filter(Message.session_id == session_id)
        .scalar()
    )
    return _build_response(session, message_count=count or 0)


@router.put("/{session_id}", response_model=SessionResponse)
def update_session(
    session_id: str,
    body: UpdateSessionRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = (
        db.query(Session)
        .filter(Session.id == session_id, Session.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if body.title is not None:
        session.title = body.title
    if body.context_prompt is not None:
        session.context_prompt = body.context_prompt
    if body.is_archived is not None:
        session.is_archived = body.is_archived

    db.commit()
    db.refresh(session)

    count = (
        db.query(func.count(Message.id))
        .filter(Message.session_id == session_id)
        .scalar()
    )
    return _build_response(session, message_count=count or 0)


@router.delete("/{session_id}", status_code=204)
def delete_session(
    session_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = (
        db.query(Session)
        .filter(Session.id == session_id, Session.user_id == current_user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    db.delete(session)
    db.commit()
