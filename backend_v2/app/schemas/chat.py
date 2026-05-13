from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    session_id: str
    content: str = Field(min_length=1)
    input_type: str = Field(default="text", pattern="^(text|voice)$")
    audio_url: Optional[str] = None  # nếu nhập từ giọng nói thì lưu URL audio


class MessageResponse(BaseModel):
    id: str
    session_id: str
    role: str
    content: str
    input_type: str
    audio_url: Optional[str]
    model_used: Optional[str]
    token_count: Optional[int]
    created_at: datetime

    class Config:
        from_attributes = True


class ChatResponse(BaseModel):
    user_message: MessageResponse
    assistant_message: MessageResponse
    response_time_ms: float
    model_used: str
