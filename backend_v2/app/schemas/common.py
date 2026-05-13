from typing import Generic, TypeVar, List
from pydantic import BaseModel

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Response chuẩn cho các endpoint trả về danh sách có phân trang"""
    items: List[T]
    total: int
    limit: int
    offset: int


class MessageResponse(BaseModel):
    """Response chung khi không trả data, chỉ trả message thông báo"""
    message: str
