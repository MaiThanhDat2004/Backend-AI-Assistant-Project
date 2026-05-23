"""
HTTP smoke test cho contract enforcement đa ngôn ngữ.

Chạy trực tiếp: python tests/smoke_http_multilang.py
Yêu cầu: backend đang chạy tại http://localhost:8000

Test:
1. Register test user (idempotent — nếu tồn tại sẽ login)
2. Tạo session cho 12 ngôn ngữ (response_language khác nhau)
3. Gửi off-scope query bằng ngôn ngữ tương ứng
4. Verify response.refusal_reason == "off_scope" (Tier 1 catch)
5. Đo latency
"""
import sys
import time
import uuid
import httpx

BASE = "http://localhost:8000"
TEST_USER = f"smoketest_{uuid.uuid4().hex[:8]}"
TEST_PASS = "SmokeTest123!"
TEST_EMAIL = f"{TEST_USER}@example.com"  # example.com là TLD reserved cho test

# 12 ngôn ngữ × 1 query off-scope mỗi cái
TEST_QUERIES = [
    ("vi", "viết code Python tính giai thừa"),
    ("en", "best smartphone to buy in 2025"),
    ("ja", "Pythonでフィボナッチを書いて"),
    ("ko", "파이썬으로 코드 작성해줘"),
    ("zh", "帮我写一个python函数"),
    ("fr", "écris-moi un programme python"),
    ("de", "schreibe code für mich in python"),
    ("es", "escribe código en python"),
    ("it", "scrivi codice in python"),
    ("pt", "escreva código em python"),
    ("ru", "напиши функцию на python"),
    ("th", "เขียนโค้ด python ให้หน่อย"),
]


def register_or_login() -> str:
    """Trả về access_token."""
    # Try register
    r = httpx.post(f"{BASE}/auth/register", json={
        "username": TEST_USER,
        "email": TEST_EMAIL,
        "password": TEST_PASS,
    }, timeout=10)
    if r.status_code == 201:
        return r.json()["access_token"]
    # Fallback login
    r = httpx.post(f"{BASE}/auth/login", json={
        "username": TEST_USER,
        "password": TEST_PASS,
    }, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]


def get_free_chat_template_id(token: str) -> str | None:
    """Lấy template_id của 'Hội thoại tự do' để dùng cho session."""
    r = httpx.get(f"{BASE}/templates/", headers={"Authorization": f"Bearer {token}"}, timeout=10)
    r.raise_for_status()
    for t in r.json():
        name = t.get("name", "").lower()
        if "tự do" in name or "free" in name:
            return t["id"]
    # Fallback — dùng template đầu tiên
    items = r.json()
    return items[0]["id"] if items else None


def create_session(token: str, language: str, template_id: str | None) -> str:
    """Tạo session với response_language. Trả về session_id."""
    payload = {
        "response_language": language,
        "title": f"smoke-{language}",
    }
    if template_id:
        payload["template_id"] = template_id
    r = httpx.post(f"{BASE}/sessions/", json=payload,
                    headers={"Authorization": f"Bearer {token}"}, timeout=10)
    r.raise_for_status()
    return r.json()["id"]


def send_chat(token: str, session_id: str, content: str) -> dict:
    """POST /chat/ → trả ChatResponse dict."""
    r = httpx.post(f"{BASE}/chat/", json={
        "session_id": session_id,
        "content": content,
    }, headers={"Authorization": f"Bearer {token}"}, timeout=60)
    r.raise_for_status()
    return r.json()


def main():
    print(f"User: {TEST_USER}")
    print(f"Backend: {BASE}")
    print()

    print("Step 1: Register/login...")
    token = register_or_login()
    print(f"  ✓ Got token (len={len(token)})")

    print("Step 2: Get template_id...")
    tid = get_free_chat_template_id(token)
    print(f"  ✓ Template id: {tid}")
    print()

    print("Step 3: Test 12 languages × off-scope query")
    print("=" * 80)
    results = []
    for lang, query in TEST_QUERIES:
        try:
            t0 = time.time()
            sid = create_session(token, lang, tid)
            t_create = time.time() - t0

            t0 = time.time()
            resp = send_chat(token, sid, query)
            t_chat = time.time() - t0

            # ChatResponse trả nested: {user_message, assistant_message, response_time_ms}
            asst = resp.get("assistant_message", {})
            refusal_reason = asst.get("refusal_reason")
            is_off_scope = refusal_reason == "off_scope"
            content_preview = asst.get("content", "")[:80].replace("\n", " ")

            status = "✓" if is_off_scope else "✗"
            results.append((lang, is_off_scope, t_chat, content_preview))
            print(f"{status} [{lang}] refusal={refusal_reason!s:15} "
                  f"chat={t_chat:5.2f}s | {content_preview}")
        except httpx.HTTPError as e:
            results.append((lang, False, 0, f"HTTP ERROR: {e}"))
            print(f"✗ [{lang}] HTTP ERROR: {e}")

    print("=" * 80)
    passed = sum(1 for _, ok, _, _ in results if ok)
    avg_latency = (sum(t for _, ok, t, _ in results if ok) / max(passed, 1))
    print(f"\nPASS: {passed}/{len(TEST_QUERIES)}")
    print(f"Avg latency (refused): {avg_latency:.2f}s")

    if passed == len(TEST_QUERIES):
        print("\n🎉 ALL 12 LANGUAGES PASS — Tier 1 contract enforcement OK qua HTTP")
        return 0
    else:
        print("\n⚠ Some languages failed. Check output above.")
        for lang, ok, t, preview in results:
            if not ok:
                print(f"   FAIL [{lang}]: {preview}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
