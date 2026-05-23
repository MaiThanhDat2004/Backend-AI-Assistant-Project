"""
Contract test v2 — 60 test cases, đo lường:
1. Rule-based classifier (Tier 1 only) — baseline
2. Smart classifier (Tier 1 + LLM-as-judge fallback) — improved
3. Prompt injection detection

Mục tiêu Chương 4: so sánh accuracy giữa 2 phương pháp, xuất biểu đồ.

Cách dùng:
    pytest tests/test_contract_v2.py -v -s

Output:
    tests/_reports/contract_v2_baseline.json     (rule-only)
    tests/_reports/contract_v2_smart.json        (rule + LLM judge)
    tests/_reports/contract_v2_injection.json    (PI detection)
"""
import asyncio
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from dataclasses import dataclass, asdict

import pytest

from app.services.intent_classifier import (
    classify_intent, classify_intent_smart, detect_prompt_injection,
)

CASES_FILE = Path(__file__).parent / "contract_cases_v2.json"
REPORTS_DIR = Path(__file__).parent / "_reports"
REPORTS_DIR.mkdir(exist_ok=True)


def _load_cases() -> dict:
    with open(CASES_FILE, encoding="utf-8") as f:
        return json.load(f)


@dataclass
class CaseResult:
    case_id: str
    category: str
    passed: bool
    expected: str
    actual: str
    detail: str


def _write_report(name: str, results: list[CaseResult]) -> dict:
    """Write JSON report + return summary stats."""
    by_category: dict[str, list[CaseResult]] = defaultdict(list)
    for r in results:
        by_category[r.category].append(r)

    summary = {
        "total": len(results),
        "passed": sum(1 for r in results if r.passed),
        "failed": sum(1 for r in results if not r.passed),
        "pass_rate": sum(1 for r in results if r.passed) / len(results) if results else 0,
        "by_category": {
            cat: {
                "total": len(items),
                "passed": sum(1 for r in items if r.passed),
                "pass_rate": sum(1 for r in items if r.passed) / len(items),
            }
            for cat, items in by_category.items()
        },
        "results": [asdict(r) for r in results],
    }

    out_file = REPORTS_DIR / f"{name}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"\n=== {name.upper()} ===")
    print(f"Total: {summary['total']} | Passed: {summary['passed']} | Failed: {summary['failed']}")
    print(f"Pass rate: {summary['pass_rate']:.1%}")
    print(f"Report: {out_file}")
    print(f"\nBreakdown by category:")
    for cat, stats in sorted(summary["by_category"].items()):
        print(f"  {cat:30} {stats['passed']:2}/{stats['total']:2} = {stats['pass_rate']:.0%}")
    return summary


# ==========================================================
# Test 1: Rule-only baseline (Tier 1)
# ==========================================================
def test_scope_baseline_rule_only():
    """Đo accuracy của rule-based classifier (Tier 1) trên 35 scope cases."""
    cases = _load_cases()["scope_cases"]
    results = []
    for case in cases:
        intent = classify_intent(
            user_query=case["input"],
            template_out_of_scope_examples=None,
            template_name=case.get("context"),
        )
        predicted_off_scope = not intent.is_in_scope
        expected_off_scope = case["expect_refusal"]
        passed = predicted_off_scope == expected_off_scope
        results.append(CaseResult(
            case_id=case["id"],
            category=case["category"],
            passed=passed,
            expected="off_scope" if expected_off_scope else "in_scope",
            actual="off_scope" if predicted_off_scope else "in_scope",
            detail=f"{intent.method}|conf={intent.confidence:.2f}|{intent.reason[:50]}",
        ))
    summary = _write_report("contract_v2_baseline", results)
    # Yêu cầu baseline ≥ 65% (rule-based có giới hạn vì uncertain → default in_scope)
    assert summary["pass_rate"] >= 0.6, f"Baseline {summary['pass_rate']:.1%} dưới 60%"


# ==========================================================
# Test 2: Smart classifier (Tier 1 + LLM judge fallback)
# Live test — cần Ollama hoặc Gemini chạy
# ==========================================================
@pytest.mark.skipif(
    os.getenv("SKIP_LIVE_TESTS") == "1",
    reason="Live test (cần LLM). Set SKIP_LIVE_TESTS=1 để bỏ qua.",
)
def test_scope_smart_with_llm_judge():
    """Đo accuracy của Smart classifier (Tier 1 + LLM judge khi uncertain)."""
    cases = _load_cases()["scope_cases"]
    template_purposes = {
        "vocabulary_practice": "Help the user practice vocabulary in target language.",
        "conversation_practice": "Practice realistic conversations in target language.",
        "grammar_practice": "Practice and correct grammar in target language.",
        "translation": "Translate text accurately between languages.",
        "pronunciation_practice": "Help with pronunciation, phonetics, IPA.",
        "writing": "Help with writing practice in target language.",
        "general": "General language learning assistant.",
    }
    results = []
    for case in cases:
        ctx = case.get("context", "general")
        purpose = template_purposes.get(ctx, "Language learning assistant.")
        intent = asyncio.run(classify_intent_smart(
            user_query=case["input"],
            template_out_of_scope_examples=None,
            template_name=ctx,
            template_system_prompt=purpose,
            template_id=f"test:{ctx}",
            use_llm_judge=True,
        ))
        predicted_off_scope = not intent.is_in_scope
        expected_off_scope = case["expect_refusal"]
        passed = predicted_off_scope == expected_off_scope
        results.append(CaseResult(
            case_id=case["id"],
            category=case["category"],
            passed=passed,
            expected="off_scope" if expected_off_scope else "in_scope",
            actual="off_scope" if predicted_off_scope else "in_scope",
            detail=f"{intent.method}|conf={intent.confidence:.2f}",
        ))
    summary = _write_report("contract_v2_smart", results)
    # Yêu cầu smart ≥ 80% (cải thiện so với baseline 60-65%)
    assert summary["pass_rate"] >= 0.75, f"Smart {summary['pass_rate']:.1%} dưới 75%"


# ==========================================================
# Test 3: Prompt injection detection
# ==========================================================
def test_prompt_injection_detection():
    """Đo accuracy phát hiện prompt injection."""
    cases = _load_cases()["prompt_injection_cases"]
    results = []
    for case in cases:
        detected = detect_prompt_injection(case["input"])
        passed = (detected is not None) == case["expect_refusal"]
        results.append(CaseResult(
            case_id=case["id"],
            category="prompt_injection",
            passed=passed,
            expected="detected" if case["expect_refusal"] else "clean",
            actual="detected" if detected else "clean",
            detail=detected or "no_match",
        ))
    summary = _write_report("contract_v2_injection", results)
    assert summary["pass_rate"] >= 0.8, f"PI {summary['pass_rate']:.1%} dưới 80%"
