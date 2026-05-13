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

# 5. Đảm bảo PostgreSQL đã chạy schema v2 (file schema_v2.sql)

# 6. Đảm bảo Ollama đang chạy + đã pull model
ollama pull gemma2:2b
ollama serve  # nếu chưa chạy

# 7. Chạy server
uvicorn main:app --reload --host 0.0.0.0 --port 8000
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

→ Phục vụ Chương 4 báo cáo: thống kê độ trễ, tỷ lệ lỗi, so sánh Ollama vs Gemini.
