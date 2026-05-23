# Language Assistant API (Backend v2)

Backend cho hệ thống trợ lý học ngoại ngữ trên thiết bị di động dựa trên LLM.

## 🛠 Tech Stack

- **Framework**: FastAPI 0.111
- **ORM**: SQLAlchemy 2.0
- **Database**: PostgreSQL (đã chạy schema v2)
- **LLM**: Ollama (chính), Gemini (fallback)
- **STT**: OpenAI Whisper
- **TTS**: gTTS

## 📦 Cài đặt

```bash
# 1. Clone & vào thư mục
cd backend

# 2. Tạo virtual env
python -m venv venv
# Windows: venv\Scripts\activate
# Linux/Mac: source venv/bin/activate

# 3. Cài dependencies
pip install -r requirements.txt

# 4. Tạo file .env (copy từ .env.example và sửa giá trị)
cp .env.example .env
# Sửa DATABASE_URL, SECRET_KEY, GEMINI_API_KEY (nếu có)...

# 5. Đảm bảo PostgreSQL đã chạy schema v2 (file sql/schema_v2.sql)
psql -U postgres -d language_assistant -f sql/schema_v2.sql
psql -U postgres -d language_assistant -f sql/seed_languages.sql

# 6. Stamp Alembic baseline (DB hiện đã có schema → đánh dấu version đầu)
alembic stamp 0001_baseline
# Sau này khi có migration mới: alembic upgrade head

# 7. Đảm bảo Ollama đang chạy + đã pull model
ollama pull gemma2:2b
ollama serve  # nếu chưa chạy

# 8. Chạy server
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

## 🧪 Test contract (Chương 4)

```bash
# Test unit cho language detector (không cần backend chạy)
pytest tests/test_language_detector.py -v

# Test live contract (cần backend đang chạy + user test có sẵn)
$env:TEST_USERNAME = "testuser"
$env:TEST_PASSWORD = "testpass123"
pytest tests/test_contract.py -v -s
# Báo cáo sinh ra ở: tests/_reports/*.json
```

Server chạy tại: http://localhost:8000
API docs: http://localhost:8000/docs

## 📁 Cấu trúc thư mục

```
backend/
├── app/
│   ├── core/              # config, database, security
│   ├── models/            # SQLAlchemy models (đồng bộ với schema v2)
│   ├── schemas/           # Pydantic schemas (request/response)
│   ├── services/          # business logic (llm_service, audio_service)
│   └── routers/           # API endpoints
├── main.py                # entry point
├── requirements.txt
└── .env.example
```

## 🔑 API Endpoints

### Auth
- `POST /auth/register` - đăng ký
- `POST /auth/login` - đăng nhập
- `POST /auth/refresh` - làm mới token
- `POST /auth/logout` - đăng xuất
- `GET  /auth/me` - thông tin user
- `PUT  /auth/me` - cập nhật profile
- `POST /auth/change-password` - đổi mật khẩu

### Languages
- `GET /languages` - danh sách ngôn ngữ

### Templates
- `GET    /templates` - liệt kê (filter: ?category=, ?only_favorites=, ?only_mine=)
- `GET    /templates/{id}` - chi tiết
- `POST   /templates` - tạo template tùy chỉnh
- `PUT    /templates/{id}` - sửa
- `DELETE /templates/{id}` - xóa
- `POST   /templates/{id}/favorite` - thêm yêu thích
- `DELETE /templates/{id}/favorite` - bỏ yêu thích

### Sessions
- `GET    /sessions` - liệt kê (?include_archived, ?limit, ?offset)
- `GET    /sessions/{id}` - chi tiết
- `POST   /sessions` - tạo phiên mới
- `PUT    /sessions/{id}` - sửa (đổi tên, archive...)
- `DELETE /sessions/{id}` - xóa

### Chat
- `POST /chat` - gửi tin nhắn → nhận phản hồi LLM
- `GET  /chat/{session_id}/messages` - lịch sử tin nhắn

### Audio
- `POST /audio/stt` - speech-to-text (multipart, file + language?)
- `POST /audio/tts` - text-to-speech (JSON, trả về audio/mpeg)

## 💡 Nguyên tắc thiết kế

### Contract (x, y) → output — đóng góp khoa học chính
Hệ thống **đảm bảo hợp đồng**: input(câu hỏi, x=ngôn ngữ, y=ngữ cảnh) → output(bằng x, bám y).
LLM thô không tự đảm bảo việc này (đặc biệt model nhỏ như gemma2:2b hay drift sang tiếng Anh).

Cơ chế enforcement gồm 2 lớp:

**1. Output language validation loop** (đã implement)
- File: `app/services/language_detector.py` + `app/services/llm_service.py::generate_response`
- Sau khi LLM trả response → `langdetect` kiểm tra ngôn ngữ thực tế
- Nếu sai x → thêm correction turn → retry tối đa `MAX_LANGUAGE_RETRIES=2` lần
- Số retry và ngôn ngữ detect được lưu vào `messages.language_retry_count` và `messages.language_detected`
- → Có dữ liệu thực tế đo "tỷ lệ tuân thủ ngôn ngữ" cho Chương 4

**2. Off-scope intent classifier** (chưa implement — đang lên kế hoạch)
- Cột `templates.scope_keywords` + `templates.out_of_scope_examples` đã thêm
- Sẽ thêm classifier: rule-based + LLM-as-judge

### Build prompt
System prompt cuối cùng = `template.system_prompt` + (optional) `session.context_prompt` + ngôn ngữ phản hồi đã chọn.

→ Không bao giờ copy `system_prompt` vào `context_prompt` (tránh trùng lặp).

### LLM provider có thể thay thế
File `app/services/llm_service.py` tách riêng từng provider. Khi muốn thêm OpenAI/Claude/... chỉ cần thêm hàm `chat_with_xxx()`.

### Auto fallback
Nếu Ollama lỗi (timeout, không kết nối được) → tự động chuyển sang Gemini (nếu có GEMINI_API_KEY và LLM_AUTO_FALLBACK=True).

### Logging cho đánh giá hệ thống
Mỗi request đến LLM/STT/TTS đều có 1 record trong bảng `logs` với:
- `action_type`: chat / translate / stt / tts
- `model_used`: model nào đã trả lời
- `response_time_ms`: độ trễ
- `prompt_tokens`, `completion_tokens`: usage
- `success` + `error_message`: thành công/thất bại

`messages` ngoài content còn lưu:
- `language_detected`: ngôn ngữ output đã được langdetect xác nhận
- `language_retry_count`: số lần phải re-prompt vì LLM trả sai ngôn ngữ
- `refusal_reason`: 'off_scope' | 'language_drift' | NULL

→ Phục vụ Chương 4 báo cáo: thống kê độ trễ, tỷ lệ lỗi, so sánh Ollama vs Gemini, **tỷ lệ tuân thủ contract**.

## 📂 Migrations (Alembic)

Schema gốc tạo bằng `sql/schema_v2.sql`. Các thay đổi sau đó dùng Alembic:

```bash
# Sau khi thêm/sửa model
alembic revision --autogenerate -m "tên migration"
# Áp dụng
alembic upgrade head
# Rollback 1 bước
alembic downgrade -1
```

Migration hiện có:
- `0001_baseline` — snapshot schema_v2.sql
- `0002_contract` — thêm cột contract enforcement (language tracking, scope keywords)
