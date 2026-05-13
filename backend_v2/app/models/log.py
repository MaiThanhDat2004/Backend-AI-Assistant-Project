import uuid
from sqlalchemy import Column, String, Text, Integer, Float, Boolean, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class Log(Base):
    __tablename__ = "logs"

    id                = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id           = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    session_id        = Column(UUID(as_uuid=True), ForeignKey("sessions.id", ondelete="SET NULL"))
    message_id        = Column(UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL"))
    action_type       = Column(String(30), nullable=False, default="chat")  # chat, translate, stt, tts, login...
    model_used        = Column(String(50))
    response_time_ms  = Column(Float)
    prompt_tokens     = Column(Integer)
    completion_tokens = Column(Integer)
    success           = Column(Boolean, nullable=False, default=True)
    error_message     = Column(Text)
    created_at        = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
