"""baseline schema (snapshot từ schema_v2.sql)

Migration này KHÔNG tạo bảng — bảng đã tồn tại trong DB (tạo từ schema_v2.sql).
Mục đích: đánh dấu trạng thái hiện tại là "version 0001" để các migration sau
áp dụng tăng dần.

Cách dùng cho DB đã tồn tại data:
    alembic stamp 0001_baseline

Cách dùng cho DB mới (fresh install):
    psql -f sql/schema_v2.sql
    psql -f sql/seed_languages.sql
    alembic stamp 0001_baseline

Revision ID: 0001_baseline
Revises:
Create Date: 2026-05-14

"""
from typing import Sequence, Union

revision: str = "0001_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # No-op: schema đã được tạo bằng schema_v2.sql.
    # Migration này chỉ tồn tại để đánh dấu baseline.
    pass


def downgrade() -> None:
    # Không hỗ trợ downgrade baseline (sẽ phá toàn bộ DB).
    pass
