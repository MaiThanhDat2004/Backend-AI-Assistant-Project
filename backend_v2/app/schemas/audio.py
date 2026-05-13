from typing import Optional
from pydantic import BaseModel, Field


class STTResponse(BaseModel):
    text: str
    language_detected: Optional[str] = None


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    language_code: str = Field(default="vi", max_length=10)
    slow: bool = False
