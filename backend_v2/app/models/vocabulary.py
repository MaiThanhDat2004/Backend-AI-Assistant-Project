import uuid
from sqlalchemy import Column, String, Text, Integer, Float, DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class UserVocabulary(Base):
    __tablename__ = "user_vocabulary"

    id                 = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id            = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    word               = Column(Text, nullable=False)
    language           = Column(String(10), ForeignKey("languages.code"), nullable=False)
    definition         = Column(Text)
    example            = Column(Text)
    notes              = Column(Text)
    source_message_id  = Column(UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL"))
    # FSRS scheduling
    repetitions        = Column(Integer, nullable=False, default=0, server_default="0")
    interval_days      = Column(Integer, nullable=False, default=0, server_default="0")
    ease_factor        = Column(Float, nullable=False, default=2.5, server_default="2.5")
    stability          = Column(Float)
    difficulty         = Column(Float)
    last_reviewed_at   = Column(DateTime(timezone=True))
    next_review_at     = Column(DateTime(timezone=True))
    created_at         = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "word", "language", name="uq_vocab_user_word_language"),
    )
