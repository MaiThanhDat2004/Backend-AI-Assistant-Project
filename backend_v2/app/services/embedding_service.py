"""
Embedding service — wraps Ollama /api/embeddings (model nomic-embed-text).

Dùng cho vector memory: embed mỗi message để retrieve quá khứ tương tự.

Design choices:
- Async (vì gọi qua HTTP, không block event loop)
- Trả None khi fail (đừng crash chat — memory là feature optional)
- Không có cache vì mỗi text khác nhau, ít trùng lặp
"""
import logging
from typing import Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "nomic-embed-text"
EMBEDDING_DIM = 768
EMBEDDING_TIMEOUT = 30.0  # nomic nhanh, 30s là dư


async def embed_text(text: str) -> Optional[list[float]]:
    """
    Trả về vector embedding của text, hoặc None nếu fail.

    Implementation: gọi Ollama /api/embeddings. Nếu Ollama không có model
    `nomic-embed-text`, sẽ trả 404 → log warning, return None.
    """
    if not text or not text.strip():
        return None
    try:
        async with httpx.AsyncClient(timeout=EMBEDDING_TIMEOUT) as client:
            response = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/embeddings",
                json={"model": EMBEDDING_MODEL, "prompt": text[:2000]},
            )
            response.raise_for_status()
            data = response.json()
        emb = data.get("embedding")
        if not emb or not isinstance(emb, list):
            logger.warning("Embed: empty response for text len=%d", len(text))
            return None
        return emb
    except Exception as e:
        logger.warning("Embed failed (will skip memory for this turn): %s", e)
        return None
