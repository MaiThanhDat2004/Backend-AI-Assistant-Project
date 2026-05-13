import uuid
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class User(Base):
    __tablename__ = "users"

    id                 = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username           = Column(String(50), unique=True, nullable=False)
    email              = Column(String(100), unique=True, nullable=False)
    password_hash      = Column(String(255), nullable=False)
    full_name          = Column(String(100))
    avatar_url         = Column(String(500))
    preferred_language = Column(String(10), ForeignKey("languages.code"))
    is_active          = Column(Boolean, nullable=False, default=True)
    last_login_at      = Column(DateTime(timezone=True))
    created_at         = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at         = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
