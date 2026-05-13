# Audit Backend v2 — Danh sách lỗi & rủi ro tiềm ẩn

> **Mục đích:** liệt kê các vấn đề trong `backend_v2/` trước khi triển khai Flutter, để bạn duyệt từng mục và quyết định sửa gì.
> **Phạm vi:** chỉ phân tích, **chưa sửa code**. Mỗi mục có: mô tả → vị trí → tác động → hướng đề xuất.
> **Quy ước ưu tiên:**
> - 🔴 **Critical** — chặn chạy/chặn nộp khóa luận, phải xử lý.
> - 🟠 **High** — ảnh hưởng tích hợp Flutter hoặc đánh giá khóa luận Chương 4.
> - 🟡 **Medium** — bug ngầm, sẽ phát sinh khi nhiều user/nhiều phiên.
> - 🟢 **Low** — dọn dẹp, tài liệu, không khẩn cấp.

---

## 🔴 Critical (4 mục)

### C1. Thiếu file `schema_v2.sql` trong repo
- **Vị trí:** README/CLAUDE.md có nhắc nhưng `find` không thấy file.
- **Tác động:** không ai dựng lại được DB từ repo → giảng viên/giám khảo không chạy được; khóa luận mất tính tái lập.
- **Đề xuất:** thêm `backend_v2/sql/schema_v2.sql` (kèm seed cho bảng `languages`, template hệ thống). Ghi rõ thứ tự chạy trong README.

### C2. STT/TTS gọi hàm SYNC bên trong endpoint `async` → block event loop
- **Vị trí:** [app/routers/audio.py](backend_v2/app/routers/audio.py) — `speech_to_text_endpoint`, `text_to_speech_endpoint` gọi trực tiếp `speech_to_text(...)` / `text_to_speech(...)` (CPU-bound, vài giây).
- **Tác động:** trong lúc Whisper transcribe 1 file, **toàn server bị treo** — Flutter app khác đang chat sẽ timeout. Đây là rủi ro số 1 khi demo nhiều thiết bị.
- **Đề xuất:** bọc bằng `await run_in_threadpool(speech_to_text, ...)` (Starlette) hoặc `asyncio.to_thread(...)`. Tương tự với TTS.

### C3. Gemini gọi SDK SYNC trong hàm `async` → block event loop
- **Vị trí:** [app/services/llm_service.py](backend_v2/app/services/llm_service.py) — `chat_with_gemini` gọi `chat.send_message(...)` đồng bộ.
- **Tác động:** tương tự C2, mọi request bị nghẽn khi đang chờ Gemini (3–10s). Nếu rơi vào fallback Ollama→Gemini thì còn lâu hơn.
- **Đề xuất:** dùng `await run_in_threadpool(chat.send_message, ...)`, hoặc chuyển sang client async của `google-genai`.

### C4. File `Test api.py` có dấu cách trong tên
- **Vị trí:** repo root (hoặc `backend_v2/` sau khi bạn move).
- **Tác động:** không import được như module, breaks pytest discovery, breaks CI, gây lỗi shell trên nhiều môi trường.
- **Đề xuất:** đổi tên `test_smoke_api.py`. Cập nhật README & CLAUDE.md.

---

## 🟠 High (9 mục)

### H1. LLM fallback bất đối xứng
- **Vị trí:** `llm_service.generate_response` — chỉ fallback khi `LLM_MODE=ollama`. Nếu primary là `gemini` và Gemini lỗi, **không** fallback về Ollama.
- **Tác động:** demo bị down khi Gemini quota hết / mạng kém.
- **Đề xuất:** fallback hai chiều, có cờ `LLM_AUTO_FALLBACK` chung; ghi rõ provider thực sự dùng vào `logs.model_used` (đã có).

### H2. Không có giới hạn dung lượng upload STT
- **Vị trí:** [app/routers/audio.py](backend_v2/app/routers/audio.py) — đọc `await file.read()` toàn bộ vào RAM.
- **Tác động:** Flutter user gửi file 200MB → server OOM. Là lỗ hổng DoS đơn giản.
- **Đề xuất:** check `Content-Length`/đọc streaming, từ chối >10–25MB; trả lỗi 413.

### H3. Refresh token không có cơ chế cleanup
- **Vị trí:** [app/models/refresh_token.py](backend_v2/app/models/refresh_token.py) có `revoked_at`, `expires_at` nhưng không job xoá.
- **Tác động:** bảng phình theo thời gian, ảnh hưởng query đăng nhập.
- **Đề xuất:** thêm endpoint admin/cron `DELETE FROM refresh_tokens WHERE expires_at < now() OR revoked_at IS NOT NULL` định kỳ; hoặc xoá lazy khi user login.

### H4. Không có token-family revocation khi refresh bị tái sử dụng
- **Vị trí:** [app/routers/auth.py](backend_v2/app/routers/auth.py) — refresh rotation đã có nhưng nếu attacker dùng lại refresh cũ đã revoke, code chỉ trả 401, **không revoke toàn bộ family**.
- **Tác động:** rủi ro bảo mật khi token bị lộ. Khóa luận có chương bảo mật nên cần nói tới.
- **Đề xuất:** khi phát hiện refresh đã `revoked_at IS NOT NULL` được dùng lại → revoke mọi refresh token của user đó. Log cảnh báo.

### H5. Logout bắt buộc cả access + refresh token
- **Tác động:** Flutter khó xử lý khi access đã hết hạn — user muốn logout nhưng API từ chối. UX kém.
- **Đề xuất:** logout chỉ cần refresh token (nó là thứ cần revoke); access JWT sẽ tự hết hạn ngắn.

### H6. Không có rate limiting
- **Tác động:** STT/TTS/LLM đều tốn tiền (Gemini) hoặc CPU (Whisper). Mobile app bị reverse-engineer → spam dễ.
- **Đề xuất:** dùng `slowapi` (FastAPI-friendly) giới hạn theo IP + user_id cho các endpoint nặng. Ghi vào tài liệu khóa luận.

### H7. Format lỗi không nhất quán → khó parse từ Flutter
- **Vị trí:** chỗ trả `HTTPException(detail=str)`, chỗ trả dict, chỗ là chuỗi.
- **Tác động:** Flutter phải viết nhiều nhánh parse → bug; thiếu `error_code` để i18n bên app.
- **Đề xuất:** chuẩn hoá envelope `{ "error": { "code": "LLM_TIMEOUT", "message": "...", "details": {...} } }` qua một `exception_handler` toàn cục.

### H8. Whisper warmup bị tắt
- **Vị trí:** [main.py](backend_v2/main.py) — `warmup_whisper()` đang comment.
- **Tác động:** request STT đầu tiên sau khi server khởi động chậm 20–40s → Flutter timeout, demo xấu.
- **Đề xuất:** bật trong `lifespan`, hoặc thêm endpoint `/admin/warmup` gọi sau deploy.

### H9. CORS có thể bị cấu hình sai cho mobile
- **Vị trí:** [main.py](backend_v2/main.py) — `CORS_ORIGINS=*` ép `allow_credentials=False`.
- **Tác động:** Flutter web build sẽ fail auth; Flutter mobile thì không sao nhưng nếu sau này có web admin sẽ vướng.
- **Đề xuất:** liệt kê origin cụ thể trong `.env` production; tài liệu hoá rõ.

---

## 🟡 Medium (10 mục)

### M1. `updated_at` không tự cập nhật
- **Vị trí:** [app/models/template.py](backend_v2/app/models/template.py), [app/models/session.py](backend_v2/app/models/session.py) — chỉ có `server_default=func.now()`, thiếu `onupdate=func.now()`.
- **Đề xuất:** thêm `onupdate=func.now()` hoặc trigger SQL.

### M2. Thứ tự message không ổn định
- **Vị trí:** [app/routers/chat.py](backend_v2/app/routers/chat.py) — order by `created_at` không có tiebreaker.
- **Tác động:** hai message ghi cùng micro-giây sẽ đảo thứ tự khi Flutter render lại.
- **Đề xuất:** `ORDER BY created_at, id`.

### M3. Auto-title so sánh chuỗi cứng `"New session"`
- **Vị trí:** [app/routers/chat.py](backend_v2/app/routers/chat.py) — `if session.title is None or session.title == "New session"`.
- **Tác động:** đa ngôn ngữ Flutter sẽ gọi `POST /sessions` với title đã dịch → auto-title không trigger.
- **Đề xuất:** thêm cờ boolean `is_auto_title` trong DB, hoặc title `NULL` mặc định.

### M4. Race condition khi 2 client cùng gửi chat
- **Vị trí:** [app/routers/chat.py](backend_v2/app/routers/chat.py) — không lock session khi append message.
- **Tác động:** Flutter mở 2 thiết bị → message bị xen.
- **Đề xuất:** chấp nhận làm tài liệu "out of scope" trong khóa luận, hoặc dùng `SELECT … FOR UPDATE` trên session.

### M5. STT detect language nhưng không validate
- **Vị trí:** `audio_service.speech_to_text` — trả `detected_lang` rồi gửi qua TTS có thể không hỗ trợ.
- **Đề xuất:** map về tập gTTS hỗ trợ hoặc trả lỗi rõ ràng cho Flutter.

### M6. Không có pagination chuẩn
- **Vị trí:** `/sessions`, `/messages` trả full list.
- **Tác động:** sau vài tuần user nhiều session → Flutter list lag.
- **Đề xuất:** cursor pagination (`?after_id=&limit=`).

### M7. JWT thiếu `jti`, không revoke được access token
- **Tác động:** đổi mật khẩu xong access cũ vẫn dùng được tới khi hết hạn.
- **Đề xuất:** access token TTL ngắn (5–15 phút) là đủ; hoặc thêm `jti` + blacklist (phức tạp hơn, tuỳ scope).

### M8. Không kiểm tra ownership rõ ràng ở vài endpoint
- **Vị trí:** kiểm tra `current_user.id == session.user_id` rải rác — dễ quên ở endpoint mới.
- **Đề xuất:** viết dependency `get_owned_session(session_id, current_user)` tái dùng.

### M9. `Test api.py` chứa credentials hard-coded
- **Tác động:** không hợp tiêu chí bảo mật khóa luận.
- **Đề xuất:** đọc từ `.env.test`, không commit credentials.

### M10. Mật khẩu min_length=6 quá yếu
- **Vị trí:** [app/schemas/auth.py](backend_v2/app/schemas/auth.py) — `RegisterRequest`.
- **Đề xuất:** ≥8 ký tự, có chữ + số. Tài liệu hoá trong Chương "Bảo mật".

---

## 🟢 Low (6 mục)

### L1. Import không dùng / dư thừa rải rác
- **Đề xuất:** chạy `ruff` 1 lần, dọn import.

### L2. Tên class `Session` trùng `sqlalchemy.orm.Session`
- **Vị trí:** [app/models/session.py](backend_v2/app/models/session.py).
- **Đề xuất:** alias `from app.models.session import Session as ChatSession` khi import nơi có nhập nhằng.

### L3. Không có pytest infra
- **Đề xuất:** thêm `tests/` + `pytest.ini`, viết test cho auth flow & chat flow để đưa vào báo cáo Chương 4.

### L4. README còn nhắc folder cũ
- **Đề xuất:** rà soát README backend_v2 cho khớp thực tế.

### L5. Logging level mặc định `INFO` nhưng nhiều `print` còn sót
- **Đề xuất:** thay bằng `logger.debug/info`.

### L6. Thiếu Dockerfile / docker-compose
- **Đề xuất:** thêm cho dễ demo (Postgres + Ollama + backend). Tăng điểm "triển khai" trong khóa luận.

---

## 📱 Mục riêng cho tích hợp Flutter

| Vấn đề | Khuyến nghị |
|---|---|
| Error envelope chuẩn | dùng `{ "error": { "code", "message", "details" } }` (xem H7) |
| Response shape không có `created_at` ISO chuẩn | đảm bảo tất cả datetime serialize ISO8601 UTC (`Z`) |
| Audio format trả về | TTS hiện trả MP3 — OK cho Flutter `just_audio` |
| STT input format | Flutter `record` thường ghi `m4a/aac` — đảm bảo Whisper nhận; document tập định dạng chấp nhận |
| HTTPS bắt buộc | mobile cấm cleartext mặc định → triển khai phải có TLS (reverse proxy) |
| Refresh token storage | document rằng Flutter phải lưu refresh token trong `flutter_secure_storage`, không SharedPreferences |
| Pagination | xem M6 |
| Timezone | Flutter user ở nhiều múi giờ → server luôn UTC, client tự convert |
| Streaming response | hiện chưa có (out of scope theo đề cương) — nhưng Flutter UX sẽ tốt hơn nếu chat có SSE; cân nhắc cho Chương 5 "Hướng phát triển" |

---

## Tổng kết & đề xuất thứ tự xử lý

**Tuần 1 (chặn demo):** C1, C2, C3, C4, H8.
**Tuần 2 (Flutter-ready):** H1, H2, H5, H7, H9 + Flutter section.
**Tuần 3 (bảo mật & dữ liệu cho Chương 4):** H3, H4, H6, M1, M2, M7, M9, M10.
**Trước khi nộp:** dọn 🟢 Low + viết tests (L3) + Dockerfile (L6).

---

**Bước tiếp theo bạn quyết định:**
1. Tôi sửa lần lượt theo nhóm 🔴 → 🟠 → … hay bạn chỉ chọn vài mục?
2. Mỗi lần sửa tôi mở PR-style (1 nhóm = 1 lượt commit) để bạn dễ rà.
3. Tôi sẽ KHÔNG sửa cho tới khi bạn chốt danh sách.
