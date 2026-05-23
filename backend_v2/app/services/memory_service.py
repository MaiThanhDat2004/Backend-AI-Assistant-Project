"""
Memory service — vector memory across sessions.

Defense angle (Chương 4): ChatGPT free không nhớ qua session. App này lưu
embedding mỗi message của user → khi user mở session mới hỏi câu tương tự,
hệ thống retrieve top-K messages cũ tương tự → inject vào prompt làm context.

Phép tính: cosine similarity giữa query embedding và message embeddings.
Lưu trữ: PostgreSQL FLOAT[] (không dùng pgvector, xem 0005 migration).

Retrieve scope:
- Chỉ trong messages của current_user (bảo mật)
- LOẠI TRỪ session đang chat (current_session_id) vì những message đó đã ở
  history hiện tại — retrieve thêm sẽ trùng
- Filter threshold để tránh noise
"""
import logging
import math
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session as DBSession

from app.models.message import Message
from app.models.session import Session as SessionModel

logger = logging.getLogger(__name__)

# Threshold cosine — query phải đủ giống message cũ mới retrieve.
# 0.5 là điểm cắt thực tế cho nomic-embed-text (xác định empirical sau test).
SIMILARITY_THRESHOLD = 0.5

# Số message retrieve tối đa (tránh nhồi quá nhiều context vào prompt)
MAX_RETRIEVED = 3

# Giới hạn số message scan để tính cosine (tránh O(n) tăng vô tận khi user
# tích lũy nhiều history). 500 messages × 768 dim × 4 byte ≈ 1.5MB — OK.
SCAN_LIMIT = 500


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity giữa 2 vector cùng chiều."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def retrieve_relevant_memory(
    db: DBSession,
    user_id: UUID,
    query_embedding: list[float],
    current_session_id: Optional[UUID] = None,
    top_k: int = MAX_RETRIEVED,
    threshold: float = SIMILARITY_THRESHOLD,
) -> list[tuple[Message, float]]:
    """
    Lấy top-K messages cũ của user có embedding tương tự query.

    Trả về list[(message, similarity)] sorted by similarity desc.
    Bỏ qua messages có embedding NULL (chưa được embed).
    """
    if not query_embedding:
        return []

    # Lấy messages của user (qua join với sessions) — chỉ những msg đã có embedding
    q = (
        db.query(Message)
        .join(SessionModel, Message.session_id == SessionModel.id)
        .filter(
            SessionModel.user_id == user_id,
            Message.embedding.isnot(None),
        )
    )
    if current_session_id is not None:
        q = q.filter(Message.session_id != current_session_id)

    candidates = q.order_by(Message.created_at.desc()).limit(SCAN_LIMIT).all()

    if not candidates:
        logger.info("Memory retrieve: no candidates (user=%s) — chưa có message cũ đã embed", user_id)
        return []

    # Tính cosine cho từng candidate
    scored = [
        (m, _cosine_similarity(query_embedding, m.embedding))
        for m in candidates
    ]
    # Log top 5 score trước khi filter — giúp debug threshold
    top_raw = sorted(scored, key=lambda p: p[1], reverse=True)[:5]
    logger.info(
        "Memory retrieve: scanned=%d, top5_sims=%s, threshold=%.2f",
        len(candidates),
        [round(s, 3) for _, s in top_raw],
        threshold,
    )
    scored = [pair for pair in scored if pair[1] >= threshold]
    scored.sort(key=lambda p: p[1], reverse=True)
    result = scored[:top_k]
    logger.info("Memory retrieve: kept=%d after threshold", len(result))
    return result


def format_memory_block(items: list[tuple[Message, float]]) -> str:
    """
    Render kết quả retrieve thành block text inject vào system prompt.
    Format gọn để LLM nhỏ (gemma2:2b) hiểu được.
    """
    if not items:
        return ""
    lines = ["RELEVANT PAST CONVERSATION (from earlier sessions):"]
    for i, (msg, sim) in enumerate(items, 1):
        speaker = "User" if msg.role == "user" else "Assistant"
        # Cắt nội dung để tránh prompt quá dài
        content = msg.content[:300].replace("\n", " ").strip()
        lines.append(f"  [{i}] {speaker} (similarity={sim:.2f}): {content}")
    lines.append(
        "Use this context only if relevant to the new question. "
        "If unrelated, ignore it."
    )
    return "\n".join(lines)
