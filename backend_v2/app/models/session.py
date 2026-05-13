import uuid
from sqlalchemy import Column, String, Text, Boolean, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class Session(Base):
    __tablename__ = "sessions"

    id                = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id           = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    template_id       = Column(UUID(as_uuid=True), ForeignKey("templates.id", ondelete="SET NULL"))
    title             = Column(String(150))
    response_language = Column(String(10), ForeignKey("languages.code"), nullable=False)
    context_prompt    = Column(Text)  # phần TÙY CHỈNH thêm của user (không lặp lại system_prompt)
    is_archived       = Column(Boolean, nullable=False, default=False)
    created_at        = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at        = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
