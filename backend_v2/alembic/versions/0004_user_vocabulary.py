"""user_vocabulary table — sổ tay từ vựng cá nhân + FSRS scheduling fields

Mỗi user có 1 deck từ vựng riêng. Khi gặp từ hay trong chat, user lưu lại
kèm definition + example. Cột FSRS (stability, difficulty, last_reviewed,
next_review) đã có sẵn để Phase B (Spaced Repetition) dùng — không cần
migration thêm.

Khác biệt với ChatGPT (phòng thủ Chương 4):
- ChatGPT không lưu từ user đã học → mỗi lần phải hỏi lại
- App này: user lưu → tự động vào lịch ôn → khác biệt thực sự

Revision ID: 0004_vocab
Revises: 0003_scope
Create Date: 2026-05-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_vocab"
down_revision: Union[str, None] = "0003_scope"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_vocabulary",
        sa.Column("id", postgresql.UUID(as_uuid=True),
                  primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("word", sa.Text(), nullable=False),
        sa.Column("language", sa.String(10),
                  sa.ForeignKey("languages.code"), nullable=False),
        sa.Column("definition", sa.Text()),
        sa.Column("example", sa.Text()),
        sa.Column("notes", sa.Text()),
        # Liên kết về tin nhắn nơi user gặp từ này — để xem context sau này
        sa.Column("source_message_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("messages.id", ondelete="SET NULL")),
        # ==========================================================
        # FSRS scheduling fields — Phase B sẽ dùng
        # ==========================================================
        sa.Column("repetitions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("interval_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ease_factor", sa.Float(), nullable=False, server_default="2.5"),
        sa.Column("stability", sa.Float()),   # FSRS
        sa.Column("difficulty", sa.Float()),  # FSRS
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("next_review_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  nullable=False, server_default=sa.text("NOW()")),
        sa.UniqueConstraint("user_id", "word", "language",
                            name="uq_vocab_user_word_language"),
    )
    # Indexes — phục vụ truy vấn nhanh trong các flow chính
    op.create_index("idx_vocab_user_id", "user_vocabulary", ["user_id"])
    op.create_index("idx_vocab_user_language", "user_vocabulary",
                    ["user_id", "language"])
    op.create_index("idx_vocab_next_review", "user_vocabulary",
                    ["user_id", "next_review_at"])


def downgrade() -> None:
    op.drop_index("idx_vocab_next_review", table_name="user_vocabulary")
    op.drop_index("idx_vocab_user_language", table_name="user_vocabulary")
    op.drop_index("idx_vocab_user_id", table_name="user_vocabulary")
    op.drop_table("user_vocabulary")
