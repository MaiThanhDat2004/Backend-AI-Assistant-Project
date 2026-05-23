"""
Unit test cho intent classifier (rule-based, không cần backend chạy).
"""
from app.services.intent_classifier import classify_intent


def test_off_scope_programming():
    r = classify_intent(
        user_query="Viết code python tính giai thừa",
        template_out_of_scope_examples=None,
    )
    assert r.is_in_scope is False
    assert "programming" in r.reason


def test_off_scope_finance():
    r = classify_intent(
        user_query="Hãy phân tích chứng khoán hôm nay",
        template_out_of_scope_examples=None,
    )
    assert r.is_in_scope is False


def test_off_scope_math():
    r = classify_intent(
        user_query="Giải phương trình bậc 2: x^2 + 3x + 2 = 0",
        template_out_of_scope_examples=None,
    )
    assert r.is_in_scope is False


def test_in_scope_translation_request():
    r = classify_intent(
        user_query="Dịch sang tiếng Anh: Tôi yêu Việt Nam",
        template_out_of_scope_examples=None,
    )
    assert r.is_in_scope is True


def test_in_scope_vocabulary_question():
    r = classify_intent(
        user_query="Cho tôi 5 từ vựng tiếng Anh chủ đề thời tiết",
        template_out_of_scope_examples=None,
    )
    assert r.is_in_scope is True


def test_in_scope_grammar_question():
    r = classify_intent(
        user_query="Phân biệt thì hiện tại đơn và hiện tại tiếp diễn",
        template_out_of_scope_examples=None,
    )
    assert r.is_in_scope is True


def test_template_specific_example_match():
    # Query có overlap >= 55% Jaccard với example, không match universal keywords
    r = classify_intent(
        user_query="xem tử vi bói toán hôm nay",
        template_out_of_scope_examples=[
            {"q": "xem tử vi bói toán", "reason": "Bói toán không phải dịch thuật"},
        ],
    )
    assert r.is_in_scope is False
    assert r.method == "rule:example"


def test_in_scope_no_signal_returns_in_scope():
    r = classify_intent(
        user_query="Hôm nay tôi muốn học từ mới",
        template_out_of_scope_examples=None,
    )
    assert r.is_in_scope is True
    assert r.method == "default"
