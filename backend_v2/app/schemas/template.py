from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field


class TemplateResponse(BaseModel):
    id: str
    name: str
    description: Optional[str]
    system_prompt: str
    default_response_language: str
    category: Optional[str]
    is_system: bool
    is_favorite: bool = False
    created_at: datetime


class CreateTemplateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = None
    system_prompt: str = Field(min_length=10)
    default_response_language: str = Field(default="vi", max_length=10)
    category: Optional[str] = Field(default=None, max_length=30)


class UpdateTemplateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = None
    system_prompt: Optional[str] = Field(default=None, min_length=10)
    default_response_language: Optional[str] = Field(default=None, max_length=10)
    category: Optional[str] = Field(default=None, max_length=30)
