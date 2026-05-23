"""contract enforcement: language tracking + scope keywords

Thêm các cột phục vụ contract (x, y) → output:
- messages.language_detected: ngôn ngữ detect được từ output thực tế (langdetect)
- messages.language_retry_count: số lần phải re-prompt do output sai ngôn ngữ
- messages.refusal_reason: 'off_scope' | 'language_drift' | NULL (assistant từ chối/redirect)
- templates.scope_keywords: từ khóa thuộc phạm vi của template
- templates.out_of_scope_examples: ví dụ off-scope (cho intent classifier learning)
- templates.cefr_level: A1/A2/B1/B2/C1/C2 (NULL nếu không áp dụng)

Revision ID: 0002_contract
Revises: 0001_baseline
Create Date: 2026-05-14

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0002_contract"
down_revision: Union[str, None] = "0001_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # messages: tracking enforcement loop
    op.add_column(
        "messages",
        sa.Column("language_detected", sa.String(10), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column(
            "language_retry_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "messages",
        sa.Column("refusal_reason", sa.String(30), nullable=True),
    )

    # templates: scope ràng buộc cho intent classifier
    op.add_column(
        "templates",
        sa.Column(
            "scope_keywords",
            postgresql.ARRAY(sa.Text()),
            nullable=True,
        ),
    )
    op.add_column(
        "templates",
        sa.Column(
            "out_of_scope_examples",
            postgresql.JSONB(),
            nullable=True,
        ),
    )
    op.add_column(
        "templates",
        sa.Column("cefr_level", sa.String(5), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("templates", "cefr_level")
    op.drop_column("templates", "out_of_scope_examples")
    op.drop_column("templates", "scope_keywords")
    op.drop_column("messages", "refusal_reason")
    op.drop_column("messages", "language_retry_count")
    op.drop_column("messages", "language_detected")
