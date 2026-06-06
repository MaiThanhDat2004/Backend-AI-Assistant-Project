"""Add messages.correction_json — Grammar Correction Layer 4

Layer 4 trong contract enforcement architecture (sau Layer 1 langdetect retry,
Layer 2 intent classifier 2-tier, Layer 3 refusal generator).

Lưu structured grammar correction JSON cho mỗi user message. Frontend gọi
endpoint /chat/correction/{message_id} sau khi AI streaming xong. Backend
chạy LLM thứ 2 (gemma2:2b) extract correction strict JSON:

{
  "has_error": bool,
  "wrong":     str,      # original user text
  "corrected": str,      # fixed version
  "diff": [{"type": "keep"|"remove"|"add", "text": str}],
  "explanation": str     # 1 short Vietnamese sentence
}

NULL = chưa chấm. {"has_error": false, ...} = chấm rồi, không có lỗi
(không render card ở frontend).

Defense (Chương 4): khác ChatGPT — em ép structured JSON output rồi render
diff visualization từng từ (strikethrough/highlight), không phải markdown
tự do. Có cache FIFO 500 + persist DB tránh re-compute.

Revision ID: 0007_correction
Revises: 0006_pron_attempts
Create Date: 2026-05-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_correction"
down_revision: Union[str, None] = "0006_pron_attempts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("correction_json", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("messages", "correction_json")
