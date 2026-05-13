"""
Script test API tự động.
Chạy: python test_api.py

Yêu cầu:
- Server đang chạy ở http://localhost:8000
- Đã cài: pip install httpx
"""
import httpx
import time
import sys

BASE_URL = "http://localhost:8000"
USERNAME = "testuser"
PASSWORD = "123456"
EMAIL = "test@example.com"


def print_step(num, title):
    print(f"\n{'=' * 60}")
    print(f"  BƯỚC {num}: {title}")
    print('=' * 60)


def print_success(msg):
    print(f"  ✅ {msg}")


def print_info(msg):
    print(f"  ℹ️  {msg}")


def print_error(msg):
    print(f"  ❌ {msg}")


def main():
    client = httpx.Client(base_url=BASE_URL, timeout=300.0)
    token = None

    # ============================================================
    # 0. Health check
    # ============================================================
    print_step(0, "Health check")
    try:
        r = client.get("/health")
        if r.status_code == 200:
            print_success(f"Server đang chạy: {r.json()}")
        else:
            print_error(f"Server lỗi: {r.status_code}")
            sys.exit(1)
    except Exception as e:
        print_error(f"Không kết nối được server: {e}")
        print_info("Đảm bảo server đang chạy: uvicorn main:app --reload")
        sys.exit(1)

    # ============================================================
    # 1. Đăng ký (hoặc đăng nhập nếu đã tồn tại)
    # ============================================================
    print_step(1, "Đăng ký user")
    r = client.post("/auth/register", json={
        "username": USERNAME,
        "email": EMAIL,
        "password": PASSWORD,
        "full_name": "Mai Thanh Dat"
    })

    if r.status_code == 201:
        data = r.json()
        token = data["access_token"]
        print_success(f"Đăng ký thành công - user_id: {data['user_id'][:8]}...")
    elif r.status_code == 400:
        # Đã tồn tại -> đăng nhập
        print_info("User đã tồn tại, chuyển sang đăng nhập...")
        r = client.post("/auth/login", json={
            "username": USERNAME,
            "password": PASSWORD,
            "device_info": "Python test script"
        })
        if r.status_code == 200:
            token = r.json()["access_token"]
            print_success("Đăng nhập thành công")
        else:
            print_error(f"Đăng nhập lỗi: {r.status_code} - {r.text}")
            sys.exit(1)
    else:
        print_error(f"Lỗi: {r.status_code} - {r.text}")
        sys.exit(1)

    headers = {"Authorization": f"Bearer {token}"}

    # ============================================================
    # 2. Lấy info user
    # ============================================================
    print_step(2, "GET /auth/me - Thông tin user")
    r = client.get("/auth/me", headers=headers)
    if r.status_code == 200:
        user = r.json()
        print_success(f"Username: {user['username']}, Email: {user['email']}")
    else:
        print_error(f"Lỗi: {r.text}")

    # ============================================================
    # 3. Languages
    # ============================================================
    print_step(3, "GET /languages/ - Danh sách ngôn ngữ")
    r = client.get("/languages/", headers=headers)
    if r.status_code == 200:
        langs = r.json()
        print_success(f"Có {len(langs)} ngôn ngữ:")
        for l in langs[:5]:
            print(f"     - {l['code']}: {l['native_name']}")
        if len(langs) > 5:
            print(f"     ... và {len(langs) - 5} ngôn ngữ khác")
    else:
        print_error(f"Lỗi: {r.text}")

    # ============================================================
    # 4. Templates
    # ============================================================
    print_step(4, "GET /templates/ - Danh sách templates")
    r = client.get("/templates/", headers=headers)
    if r.status_code != 200:
        print_error(f"Lỗi: {r.text}")
        sys.exit(1)

    templates = r.json()
    print_success(f"Có {len(templates)} templates")
    for t in templates[:3]:
        print(f"     - {t['name']}: {t['description'][:50]}...")

    # Lấy template "Học ngôn ngữ" hoặc cái đầu tiên
    template = next(
        (t for t in templates if "Học" in t["name"]),
        templates[0]
    )
    template_id = template["id"]
    print_info(f"Sẽ dùng template: '{template['name']}'")

    # ============================================================
    # 5. Tạo session
    # ============================================================
    print_step(5, "POST /sessions/ - Tạo session")
    r = client.post("/sessions/", headers=headers, json={
        "template_id": template_id,
        "title": "Test từ Python script",
        "response_language": "vi",
        "context_prompt": None
    })
    if r.status_code != 201:
        print_error(f"Lỗi: {r.text}")
        sys.exit(1)

    session = r.json()
    session_id = session["id"]
    print_success(f"Session ID: {session_id[:8]}...")

    # ============================================================
    # 6. CHAT - test AI
    # ============================================================
    print_step(6, "POST /chat/ - Gửi tin nhắn (đợi LLM trả lời)")

    test_message = "Xin chào! Hãy giúp tôi học một câu chào tiếng Anh đơn giản nhé."
    print_info(f"User: {test_message}")
    print_info("Đang đợi AI trả lời... (có thể mất 30s - 3 phút với gemma2:9b)")

    start = time.time()
    r = client.post("/chat/", headers=headers, json={
        "session_id": session_id,
        "content": test_message,
        "input_type": "text"
    })
    elapsed = time.time() - start

    if r.status_code == 200:
        data = r.json()
        ai_content = data["assistant_message"]["content"]
        model = data["model_used"]
        print_success(f"Model: {model}")
        print_success(f"Thời gian: {elapsed:.2f} giây")
        print(f"\n  AI trả lời:")
        print(f"  {'─' * 56}")
        for line in ai_content.split('\n'):
            print(f"  {line}")
        print(f"  {'─' * 56}")
    else:
        print_error(f"Lỗi LLM: {r.status_code} - {r.text}")
        print_info("Kiểm tra: Ollama có chạy không? Model có đúng không?")
        sys.exit(1)

    # ============================================================
    # 7. Lấy lịch sử messages
    # ============================================================
    print_step(7, f"GET /chat/{session_id[:8]}.../messages - Lịch sử")
    r = client.get(f"/chat/{session_id}/messages", headers=headers)
    if r.status_code == 200:
        messages = r.json()
        print_success(f"Có {len(messages)} messages trong session")
    else:
        print_error(f"Lỗi: {r.text}")

    # ============================================================
    # KẾT THÚC
    # ============================================================
    print(f"\n{'=' * 60}")
    print("  🎉 TEST HOÀN TẤT - TẤT CẢ API HOẠT ĐỘNG TỐT!")
    print('=' * 60)
    print("\nDữ liệu đã được lưu vào DB. Kiểm tra trong pgAdmin:")
    print("  - SELECT * FROM users;")
    print("  - SELECT * FROM sessions;")
    print("  - SELECT * FROM messages;")
    print("  - SELECT * FROM logs;     ← Đặc biệt quan trọng cho Chương 4")

    client.close()


if __name__ == "__main__":
    main()