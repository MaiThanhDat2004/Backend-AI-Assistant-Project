"""Add pronunciation_attempts — lưu mỗi lần user luyện phát âm

Defense (Chương 4): để defend "đo tiến bộ phát âm theo thời gian", phải có
bảng lịch sử. Mỗi attempt = 1 row. Có thể:
- Hiển thị list lịch sử cá nhân (UI)
- Tính avg score / streak / total (stats)
- Plot điểm theo ngày 14d (chart)
- (Future) SRS cho câu phát âm yếu

Quan hệ:
- user_id FK users (CASCADE delete khi user xóa account)
- session_id FK sessions (SET NULL — attempt vẫn còn khi session bị xóa)
- message_id FK messages (SET NULL — vẫn còn khi message gốc bị xóa)

wrong_words lưu JSONB cho dễ hiển thị + analyze sau này.

Revision ID: 0006_pron_attempts
Revises: 0005_msg_embed
Create Date: 2026-05-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0006_pron_attempts"
down_revision: Union[str, None] = "0005_msg_embed"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pronunciation_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True),
                  primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("sessions.id", ondelete="SET NULL")),
        sa.Column("message_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("messages.id", ondelete="SET NULL")),
        sa.Column("reference_text", sa.Text(), nullable=False),
        sa.Column("transcription", sa.Text(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("rating", sa.String(20), nullable=False),  # 'good'|'fair'|'needs_work'
        sa.Column("language", sa.String(10)),
        sa.Column("wrong_words", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  nullable=False, server_default=sa.text("NOW()")),
    )
    op.create_index("idx_pron_user_created", "pronunciation_attempts",
                    ["user_id", "created_at"])
    op.create_index("idx_pron_user_language", "pronunciation_attempts",
                    ["user_id", "language"])


def downgrade() -> None:
    op.drop_index("idx_pron_user_language", table_name="pronunciation_attempts")
    op.drop_index("idx_pron_user_created", table_name="pronunciation_attempts")
    op.drop_table("pronunciation_attempts")
