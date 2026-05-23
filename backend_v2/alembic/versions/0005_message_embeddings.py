"""Add embedding column to messages — long-term vector memory across sessions

Mục đích: lưu embedding của mỗi message (cả user + assistant) để truy vấn lại
khi user mở session mới. Phân biệt rõ với ChatGPT: ChatGPT free không nhớ qua
session — app này có "memory" thực sự.

Lựa chọn lưu trữ: PostgreSQL FLOAT[] (array), KHÔNG dùng pgvector extension vì:
- pgvector cài trên Windows phức tạp (cần Visual Studio build tools)
- Corpus size dự kiến < 100k messages/user → in-memory cosine đủ nhanh
- Khi scale → đổi cột sang vector(768) + cài pgvector, code retrieve giữ nguyên

Dimension 768 = nomic-embed-text output dimension.

Revision ID: 0005_msg_embed
Revises: 0004_vocab
Create Date: 2026-05-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005_msg_embed"
down_revision: Union[str, None] = "0004_vocab"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # NULL = chưa embed. Embed background hoặc lazy khi cần retrieve.
    op.add_column(
        "messages",
        sa.Column("embedding", postgresql.ARRAY(sa.Float()), nullable=True),
    )
    # Không index cho FLOAT[] (Postgres không index ARRAY hữu ích cho cosine).
    # Retrieve: SELECT WHERE user filter → fetch nhỏ → compute cosine in-memory.


def downgrade() -> None:
    op.drop_column("messages", "embedding")
