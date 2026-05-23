"""
Unit test cho language_detector.
Đảm bảo cơ chế detect không phá vỡ khi gặp text edge case.
"""
from app.services.language_detector import detect_language, is_language_match


def test_detect_vietnamese():
    text = "Xin chào, hôm nay trời rất đẹp và tôi muốn đi dạo công viên cùng bạn bè"
    assert detect_language(text) == "vi"


def test_detect_english():
    text = "Hello, today the weather is very nice and I want to walk in the park"
    assert detect_language(text) == "en"


def test_detect_too_short_returns_none():
    # Text < 20 ký tự thật → không detect (tránh false positive)
    assert detect_language("Hello") is None
    assert detect_language("Xin chào") is None
    assert detect_language("") is None


def test_detect_empty_or_whitespace():
    assert detect_language("") is None
    assert detect_language("   \n\t  ") is None


def test_is_language_match_uncertain_accepted():
    # Text quá ngắn → detect None → coi như match (không phạt LLM)
    assert is_language_match("Hi", "vi") is True


def test_is_language_match_correct():
    assert is_language_match(
        "Hôm nay tôi đi học sớm vì có bài kiểm tra môn toán",
        "vi",
    ) is True


def test_is_language_match_wrong():
    assert is_language_match(
        "Today I went to school early because I had a math test",
        "vi",
    ) is False
