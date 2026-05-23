import uuid
from sqlalchemy import Column, String, Text, Boolean, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID, ARRAY, JSONB
from app.core.database import Base


class Template(Base):
    __tablename__ = "templates"

    id                        = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_by                = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    name                      = Column(String(100), nullable=False)
    description               = Column(Text)
    system_prompt             = Column(Text, nullable=False)
    default_response_language = Column(String(10), ForeignKey("languages.code"), nullable=False, default="vi")
    category                  = Column(String(30))
    is_system                 = Column(Boolean, nullable=False, default=False)
    is_active                 = Column(Boolean, nullable=False, default=True)
    # Scope enforcement: dùng cho intent classifier (in-scope vs off-scope)
    scope_keywords            = Column(ARRAY(Text))           # vd: ['translate', 'grammar', 'vocabulary']
    out_of_scope_examples     = Column(JSONB)                 # vd: [{"q": "code python", "reason": "không liên quan ngôn ngữ"}]
    cefr_level                = Column(String(5))             # A1/A2/B1/B2/C1/C2 (NULL nếu không áp dụng)
    created_at                = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at                = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
