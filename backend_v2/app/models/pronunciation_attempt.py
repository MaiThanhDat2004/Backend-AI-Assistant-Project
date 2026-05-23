import uuid
from sqlalchemy import Column, String, Text, Float, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.core.database import Base


class PronunciationAttempt(Base):
    """1 lần user luyện phát âm 1 câu — lưu lịch sử để đo tiến bộ."""
    __tablename__ = "pronunciation_attempts"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id         = Column(UUID(as_uuid=True),
                             ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    session_id      = Column(UUID(as_uuid=True),
                             ForeignKey("sessions.id", ondelete="SET NULL"))
    message_id      = Column(UUID(as_uuid=True),
                             ForeignKey("messages.id", ondelete="SET NULL"))
    reference_text  = Column(Text, nullable=False)
    transcription   = Column(Text, nullable=False)
    score           = Column(Float, nullable=False)
    rating          = Column(String(20), nullable=False)
    language        = Column(String(10))
    wrong_words     = Column(JSONB)
    created_at      = Column(DateTime(timezone=True),
                             server_default=func.now(), nullable=False)
