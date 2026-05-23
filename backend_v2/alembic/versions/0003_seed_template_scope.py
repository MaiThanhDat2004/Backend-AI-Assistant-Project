"""seed scope_keywords và out_of_scope_examples cho 12 system templates

Populate dữ liệu phục vụ Intent Classifier. Mỗi template hệ thống được gán:
- scope_keywords: từ khóa thuộc phạm vi của template
- out_of_scope_examples: ví dụ câu hỏi nằm NGOÀI phạm vi (có giải thích)

Khi user gửi câu hỏi → IntentClassifier so khớp với 2 trường này để quyết định
in-scope/off-scope. Cụ thể logic ở app/services/intent_classifier.py.

Revision ID: 0003_scope
Revises: 0002_contract
Create Date: 2026-05-14
"""
from typing import Sequence, Union
import json

from alembic import op
import sqlalchemy as sa

revision: str = "0003_scope"
down_revision: Union[str, None] = "0002_contract"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (category, scope_keywords, out_of_scope_examples)
# scope_keywords: NÊN trong scope — không dùng để refuse, dùng cho UI/search/báo cáo
# out_of_scope_examples: thực sự dùng để refuse — mỗi example có 'q' (query mẫu) và 'reason'
TEMPLATE_SCOPE_MAP = {
    "translation": {
        "scope_keywords": ["translate", "dịch", "meaning", "phrase", "câu", "từ"],
        "out_of_scope_examples": [
            {"q": "viết code python tính giai thừa", "reason": "Lập trình không phải dịch thuật"},
            {"q": "công thức nấu phở", "reason": "Hướng dẫn nấu ăn không phải dịch thuật"},
            {"q": "phân tích chứng khoán", "reason": "Tài chính không phải dịch thuật"},
            {"q": "giải phương trình bậc 2", "reason": "Toán học không phải dịch thuật"},
            {"q": "đánh giá smartphone", "reason": "Review sản phẩm không phải dịch thuật"},
        ],
    },
    "general": {  # "Học ngôn ngữ" - chung chung nhất, refuse ít hơn
        "scope_keywords": ["language", "learn", "word", "sentence", "ngôn ngữ", "học"],
        "out_of_scope_examples": [
            {"q": "viết code python", "reason": "Lập trình không liên quan học ngôn ngữ"},
            {"q": "phân tích chứng khoán", "reason": "Tài chính không liên quan ngôn ngữ"},
            {"q": "chẩn đoán bệnh giúp tôi", "reason": "Y tế cần chuyên gia, không phải trợ lý ngôn ngữ"},
        ],
    },
    "speaking": {  # Luyện hội thoại, nhập vai, luyện trình bày
        "scope_keywords": ["conversation", "speak", "dialogue", "practice", "hội thoại", "giao tiếp"],
        "out_of_scope_examples": [
            {"q": "viết code python", "reason": "Lập trình không phải luyện hội thoại"},
            {"q": "phân tích báo cáo tài chính", "reason": "Tài chính không phải luyện hội thoại"},
            {"q": "công thức nấu món", "reason": "Hướng dẫn nấu ăn không phải luyện hội thoại"},
            {"q": "tư vấn mua điện thoại", "reason": "Tư vấn mua hàng không phải luyện hội thoại"},
        ],
    },
    "grammar": {  # Chuyên gia ngữ pháp
        "scope_keywords": ["grammar", "sentence", "tense", "structure", "ngữ pháp", "câu", "thì"],
        "out_of_scope_examples": [
            {"q": "viết code python", "reason": "Lập trình không phải ngữ pháp"},
            {"q": "viết bài luận về biến đổi khí hậu", "reason": "Viết bài luận dài không phải luyện ngữ pháp"},
            {"q": "tính 25 nhân 47", "reason": "Toán học không phải ngữ pháp"},
            {"q": "công thức nấu phở", "reason": "Nấu ăn không phải ngữ pháp"},
        ],
    },
    "pronunciation": {  # Huấn luyện phát âm
        "scope_keywords": ["pronounce", "phonetic", "sound", "syllable", "phát âm", "IPA"],
        "out_of_scope_examples": [
            {"q": "viết code python", "reason": "Lập trình không phải phát âm"},
            {"q": "recommend nhà hàng ngon", "reason": "Gợi ý địa điểm không phải luyện phát âm"},
            {"q": "phân tích chứng khoán", "reason": "Tài chính không phải phát âm"},
        ],
    },
    "vocabulary": {  # Xây dựng từ vựng, giải thích thành ngữ
        "scope_keywords": ["vocabulary", "word", "meaning", "từ vựng", "nghĩa", "từ"],
        "out_of_scope_examples": [
            {"q": "viết code python tính giai thừa", "reason": "Lập trình không phải học từ vựng"},
            {"q": "công thức nấu phở bò chi tiết", "reason": "Hướng dẫn nấu ăn không phải học từ vựng (nhưng học TỪ VỰNG về nấu ăn thì OK)"},
            {"q": "tính 25 * 47", "reason": "Toán học không phải học từ vựng"},
            {"q": "tư vấn mua xe", "reason": "Tư vấn mua hàng không phải học từ vựng"},
        ],
    },
    "writing": {  # Góp ý bài viết, luyện chính tả
        "scope_keywords": ["write", "essay", "text", "paragraph", "viết", "bài luận", "chính tả"],
        "out_of_scope_examples": [
            {"q": "viết code python", "reason": "Lập trình không phải luyện viết"},
            {"q": "phân tích chứng khoán", "reason": "Tài chính không phải luyện viết"},
            {"q": "tư vấn mua điện thoại", "reason": "Tư vấn mua hàng không phải luyện viết"},
        ],
    },
    "reading": {  # Đọc hiểu văn bản
        "scope_keywords": ["read", "comprehension", "passage", "đọc hiểu", "văn bản"],
        "out_of_scope_examples": [
            {"q": "viết code python", "reason": "Lập trình không phải đọc hiểu"},
            {"q": "công thức nấu phở", "reason": "Nấu ăn không phải đọc hiểu"},
            {"q": "phân tích chứng khoán", "reason": "Tài chính không phải đọc hiểu"},
        ],
    },
}


def upgrade() -> None:
    conn = op.get_bind()
    for category, data in TEMPLATE_SCOPE_MAP.items():
        conn.execute(
            sa.text(
                """
                UPDATE templates
                SET scope_keywords = :sk,
                    out_of_scope_examples = CAST(:oos AS JSONB)
                WHERE category = :cat AND is_system = TRUE
                """
            ),
            {
                "sk": data["scope_keywords"],
                "oos": json.dumps(data["out_of_scope_examples"], ensure_ascii=False),
                "cat": category,
            },
        )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE templates SET scope_keywords = NULL, out_of_scope_examples = NULL WHERE is_system = TRUE"
        )
    )
