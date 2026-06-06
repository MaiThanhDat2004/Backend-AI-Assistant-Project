import uuid
from sqlalchemy import Column, String, Text, Integer, Float, DateTime, ForeignKey, CheckConstraint, func
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from app.core.database import Base


class Message(Base):
    __tablename__ = "messages"

    id                   = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id           = Column(UUID(as_uuid=True), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    role                 = Column(String(10), nullable=False)
    content              = Column(Text, nullable=False)
    input_type           = Column(String(10), nullable=False, default="text")
    audio_url            = Column(String(500))
    model_used           = Column(String(50))   # 'ollama:gemma2:2b', 'gemini-1.5-flash'... dùng để báo cáo Chương 4
    token_count          = Column(Integer)
    # Contract enforcement metrics (Chương 4): đo lường mức độ tuân thủ hợp đồng (x, y) → output
    language_detected    = Column(String(10))   # ngôn ngữ detect được từ output thực tế (langdetect)
    language_retry_count = Column(Integer, nullable=False, default=0, server_default="0")
    refusal_reason       = Column(String(30))   # 'off_scope' | 'language_drift' | NULL
    # Vector memory: 768-dim embedding của content (nomic-embed-text). NULL khi chưa embed.
    embedding            = Column(ARRAY(Float))
    # Layer 4 — Grammar correction JSON. NULL = chưa chấm. JSON-encoded dict
    # {has_error, wrong, corrected, diff[], explanation}. Xem migration 0007.
    correction_json      = Column(Text)
    created_at           = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="messages_role_check"),
        CheckConstraint("input_type IN ('text', 'voice')", name="messages_input_type_check"),
    )
