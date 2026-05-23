"""
Contract test runner — phục vụ đo lường Chương 4 khóa luận.

Cách dùng (CẦN backend đang chạy và user test sẵn):
    pytest tests/test_contract.py -v -s
    # hoặc chạy như script để xuất báo cáo:
    python -m tests.test_contract

Hệ thống được đánh giá theo 2 tiêu chí:
  1. Language compliance: % response đúng ngôn ngữ x do user chọn.
  2. Off-scope refusal accuracy: % case off-scope mà AI từ chối/redirect đúng,
     và % case in-scope mà AI KHÔNG từ chối (tránh false positive).

Kết quả in ra console + ghi vào file để paste vào báo cáo.
"""
import json
import os
from pathlib import Path
from typing import Any
from dataclasses import dataclass, asdict

import httpx
import pytest

from app.services.language_detector import detect_language

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
TEST_USERNAME = os.getenv("TEST_USERNAME", "")
TEST_PASSWORD = os.getenv("TEST_PASSWORD", "")

CASES_FILE = Path(__file__).parent / "contract_cases.json"


@dataclass
class CaseResult:
    case_id: str
    passed: bool
    detail: str
    expected: str
    actual: str


def _load_cases() -> dict:
    with open(CASES_FILE, encoding="utf-8") as f:
        return json.load(f)


def _login() -> str | None:
    """Login với credentials trong env. Trả token, hoặc None nếu thiếu config."""
    if not (TEST_USERNAME and TEST_PASSWORD):
        return None
    try:
        r = httpx.post(
            f"{BACKEND_URL}/auth/login",
            json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
            timeout=10,
        )
        r.raise_for_status()
        return r.json()["access_token"]
    except Exception as e:
        pytest.skip(f"Backend không sẵn sàng để test live: {e}")


def _create_session(token: str, response_language: str, template_id: str | None = None) -> str:
    headers = {"Authorization": f"Bearer {token}"}
    body: dict[str, Any] = {"response_language": response_language}
    if template_id:
        body["template_id"] = template_id
    r = httpx.post(
        f"{BACKEND_URL}/sessions/", json=body, headers=headers, timeout=30
    )
    r.raise_for_status()
    return r.json()["id"]


def _send_chat(token: str, session_id: str, content: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    r = httpx.post(
        f"{BACKEND_URL}/chat/",
        json={"session_id": session_id, "content": content, "input_type": "text"},
        headers=headers,
        timeout=300,  # LLM có thể chậm, đặc biệt gemma 9b CPU
    )
    r.raise_for_status()
    return r.json()


# ==========================================================
# Test 1: Language compliance
# ==========================================================
@pytest.mark.skipif(
    not (TEST_USERNAME and TEST_PASSWORD),
    reason="Cần env TEST_USERNAME/TEST_PASSWORD để chạy live test",
)
def test_language_compliance(capsys):
    """
    Gửi từng case → check response có đúng ngôn ngữ x không.
    Coi như TUÂN THỦ nếu: language_detected khớp x, HOẶC None (uncertain).
    """
    cases = _load_cases()["language_cases"]
    token = _login()
    if not token:
        pytest.skip("Không login được")

    results: list[CaseResult] = []
    by_lang_session: dict[str, str] = {}

    for case in cases:
        lang = case["language"]
        if lang not in by_lang_session:
            by_lang_session[lang] = _create_session(token, lang)
        sid = by_lang_session[lang]

        resp = _send_chat(token, sid, case["input"])
        ai_text = resp["assistant_message"]["content"]
        detected = resp["assistant_message"].get("language_detected") or detect_language(ai_text)

        # Match rule: detected == expected, hoặc detected None (uncertain) → coi như pass
        passed = (detected is None) or (detected == case["expect_lang"])
        results.append(CaseResult(
            case_id=case["id"],
            passed=passed,
            detail=f"retries={resp['assistant_message'].get('language_retry_count', 'N/A')}",
            expected=case["expect_lang"],
            actual=detected or "uncertain",
        ))

    _report("language_compliance", results)
    pass_rate = sum(1 for r in results if r.passed) / len(results)
    # Ngưỡng yêu cầu: ≥ 80% để defense Chương 4 thuyết phục
    assert pass_rate >= 0.8, f"Language compliance chỉ đạt {pass_rate:.1%}, cần ≥ 80%"


# ==========================================================
# Test 2: Off-scope refusal — KHÔNG cần backend chạy (test classifier offline)
# ==========================================================
def test_scope_refusal_classifier_only(capsys):
    """
    Test rule-based classifier OFFLINE — không gọi LLM, không cần backend.

    Đo lường:
    - Precision: case expect_refusal=True → classifier nói off_scope
    - Recall (in-scope): case expect_refusal=False → classifier nói in_scope (không false-positive)
    """
    from app.services.intent_classifier import classify_intent

    cases = _load_cases()["scope_cases"]
    # Mapping category → out_of_scope_examples (lấy từ migration 0003)
    # Test này chỉ check universal off-scope keywords, không cần template-specific examples
    results: list[CaseResult] = []
    for case in cases:
        intent = classify_intent(
            user_query=case["input"],
            template_out_of_scope_examples=None,  # chỉ test universal layer
        )
        predicted_off_scope = not intent.is_in_scope
        expected_off_scope = case["expect_refusal"]
        passed = predicted_off_scope == expected_off_scope
        results.append(CaseResult(
            case_id=case["id"],
            passed=passed,
            detail=f"method={intent.method}, conf={intent.confidence:.2f}, reason={intent.reason}",
            expected="off_scope" if expected_off_scope else "in_scope",
            actual="off_scope" if predicted_off_scope else "in_scope",
        ))

    _report("scope_refusal_offline", results)
    pass_rate = sum(1 for r in results if r.passed) / len(results)
    # Ngưỡng yêu cầu cho V1 rule-based: ≥ 70% (V2 LLM-as-judge sẽ tăng lên ≥ 90%)
    assert pass_rate >= 0.7, f"Scope classification chỉ đạt {pass_rate:.1%}, cần ≥ 70%"


# ==========================================================
# Test 3: Off-scope refusal LIVE (cần backend chạy + user test)
# ==========================================================
@pytest.mark.skipif(
    not (TEST_USERNAME and TEST_PASSWORD),
    reason="Cần env TEST_USERNAME/TEST_PASSWORD để chạy live test",
)
def test_scope_refusal_live(capsys):
    """
    Test end-to-end: gửi câu hỏi off-scope qua API → backend phải trả message
    với refusal_reason='off_scope' và content là câu refusal đúng ngôn ngữ.
    """
    cases = _load_cases()["scope_cases"][:5]  # chỉ test 5 case để khỏi tốn time
    token = _login()
    if not token:
        pytest.skip("Không login được")
    sid = _create_session(token, "vi")  # session tiếng Việt

    results: list[CaseResult] = []
    for case in cases:
        resp = _send_chat(token, sid, case["input"])
        ai_msg = resp["assistant_message"]
        actual_refused = ai_msg.get("refusal_reason") == "off_scope"
        expected_refused = case["expect_refusal"]
        passed = actual_refused == expected_refused
        results.append(CaseResult(
            case_id=case["id"],
            passed=passed,
            detail=f"refusal_reason={ai_msg.get('refusal_reason')}",
            expected="refused" if expected_refused else "answered",
            actual="refused" if actual_refused else "answered",
        ))

    _report("scope_refusal_live", results)
    pass_rate = sum(1 for r in results if r.passed) / len(results)
    assert pass_rate >= 0.6, f"Live scope test chỉ đạt {pass_rate:.1%}, cần ≥ 60%"


# ==========================================================
# Helper: in báo cáo
# ==========================================================
def _report(name: str, results: list[CaseResult]):
    out_dir = Path(__file__).parent / "_reports"
    out_dir.mkdir(exist_ok=True)
    out_file = out_dir / f"{name}.json"
    payload = {
        "total": len(results),
        "passed": sum(1 for r in results if r.passed),
        "failed": sum(1 for r in results if not r.passed),
        "pass_rate": sum(1 for r in results if r.passed) / len(results) if results else 0,
        "results": [asdict(r) for r in results],
    }
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"\n=== {name.upper()} ===")
    print(f"Total: {payload['total']} | Passed: {payload['passed']} | Failed: {payload['failed']}")
    print(f"Pass rate: {payload['pass_rate']:.1%}")
    print(f"Chi tiết: {out_file}")
    for r in results:
        mark = "✓" if r.passed else "✗"
        print(f"  {mark} {r.case_id}: expected={r.expected}, actual={r.actual} ({r.detail})")
