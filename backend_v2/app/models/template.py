import uuid
from sqlalchemy import Column, String, Text, Boolean, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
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
    created_at                = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at                = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
