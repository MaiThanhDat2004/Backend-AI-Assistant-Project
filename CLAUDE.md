# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository layout

This repo holds **only the backend** of a mobile language-learning assistant. The active code lives in [backend_v2/](backend_v2/) (FastAPI + SQLAlchemy + PostgreSQL). The root also contains [Test api.py](Test%20api.py), an end-to-end smoke script against a running server (note: filename has a space; invoke with quotes).

Comments and prose in source files are written in Vietnamese — preserve that style when editing existing files.

## Commands

All commands run from [backend_v2/](backend_v2/) with the venv activated (`venv\Scripts\activate` on Windows).

```powershell
# Install deps
pip install -r requirements.txt

# Run dev server (reload on change)
uvicorn main:app --reload --host 0.0.0.0 --port 8000
# → http://localhost:8000  •  Swagger: http://localhost:8000/docs

# Smoke-test the running server (from repo root)
python "Test api.py"
```

There is **no test framework, linter, or formatter configured** — don't invent commands for them. If asked to add tests, confirm the framework first.

External services that must be up before `uvicorn` will be useful:
- PostgreSQL reachable at `DATABASE_URL`, already migrated to schema v2.
- Ollama at `OLLAMA_BASE_URL` (default `http://localhost:11434`) with the model from `OLLAMA_MODEL` pulled (e.g. `ollama pull gemma2:2b`). If Ollama is down and `GEMINI_API_KEY` is set, the service falls back automatically (see below).

## Architecture

Standard FastAPI layered layout under [backend_v2/app/](backend_v2/app/):
`routers/` (HTTP) → `services/` (business logic) → `models/` (SQLAlchemy) ↔ `schemas/` (Pydantic). `core/` holds `config.py` (pydantic-settings from `.env`), `database.py` (engine + `get_db` dependency), `security.py` (bcrypt + JWT access tokens + opaque SHA-256-hashed refresh tokens).

A few cross-cutting design points that aren't obvious from a single file:

**Prompt assembly (the core of the project).** [llm_service.build_system_prompt](backend_v2/app/services/llm_service.py#L39) composes the final system prompt as `template.system_prompt` + optional `session.context_prompt` + a strict "respond in `response_language`, stay in scope" rules block. **Never copy `template.system_prompt` into `session.context_prompt`** — `context_prompt` is purely the user's per-session add-on. Violating this duplicates instructions and was a deliberate fix from v1.

**LLM provider abstraction with auto-fallback.** [llm_service.generate_response](backend_v2/app/services/llm_service.py#L137) dispatches on `settings.LLM_MODE` (`ollama` | `gemini`). If the primary is Ollama and it raises, and `LLM_AUTO_FALLBACK=True` and `GEMINI_API_KEY` is set, it transparently retries on Gemini. Add new providers by writing a `chat_with_xxx(messages, system_prompt) -> LLMResult` function and wiring it into the dispatcher — keep the `LLMResult` (content + `model_used` + token counts) shape so logging stays uniform.

**Chat flow is transaction-aware.** [routers/chat.py send_message](backend_v2/app/routers/chat.py#L46) only persists the user message + assistant message once the LLM call succeeds; on failure it still writes a `logs` row (with `success=False` and `error_message`) and returns 502 so the client can retry without polluting history. The `logs` table ([models/log.py](backend_v2/app/models/log.py)) records `model_used`, `response_time_ms`, prompt/completion tokens, and success/error for every chat/STT/TTS call — this is the data source for the latency / error-rate / Ollama-vs-Gemini analysis in the thesis ("Chương 4"), so don't remove fields or skip logging on the error path.

**Audio service caches heavy models.** [services/audio_service.py](backend_v2/app/services/audio_service.py) lazy-loads a single `faster_whisper.WhisperModel` (CPU, int8) on first STT call. `warmup_whisper()` runs at startup via `lifespan` (async, in threadpool). TTS uses gTTS and validates the language code against `tts_langs()` before synthesis. STT/TTS both run in `asyncio.to_thread` to avoid blocking the event loop.

**Auth.** Access tokens are JWTs with `type: "access"` (validated in [decode_access_token](backend_v2/app/core/security.py#L44)). Refresh tokens are *not* JWTs — they're random URL-safe strings stored as SHA-256 hashes in the `refresh_tokens` table. `get_current_user` is the FastAPI dependency every protected route uses. Logout only requires the refresh token (no valid access token needed).

**LLM fallback is bidirectional.** Ollama → Gemini and Gemini → Ollama, controlled by `LLM_AUTO_FALLBACK=True` in `.env`.

**Config.** All knobs come from [backend_v2/.env](backend_v2/.env) via `pydantic-settings`. `case_sensitive=True`, so env var names must match field names exactly. `CORS_ORIGINS` is a comma-separated string parsed in `main.py`; setting it to `*` forces `allow_credentials=False` (browsers reject the combo).

## API Reference (for Flutter integration)

Base URL: `http://<host>:8000`. All protected endpoints require `Authorization: Bearer <access_token>`.

**Error envelope** — all errors return the same shape:
```json
{ "error": { "code": "401", "message": "..." } }
```
Validation errors (422) add `"details": [...]`. Parse `error.message` for display.

### Auth  `/auth`
| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/auth/register` | — | Body: `{username, email, password(≥8), full_name?}`. Returns `TokenResponse`. |
| POST | `/auth/login` | — | Body: `{username, password, device_info?}`. Returns `TokenResponse`. |
| POST | `/auth/refresh` | — | Body: `{refresh_token}`. Returns new `TokenResponse` (rotation). |
| POST | `/auth/logout` | — | Body: `{refresh_token}`. Revokes token. No access token needed. |
| GET  | `/auth/me` | ✓ | Returns `UserResponse`. |
| PUT  | `/auth/me` | ✓ | Body: `{full_name?, avatar_url?, preferred_language?}`. |
| POST | `/auth/change-password` | ✓ | Body: `{old_password, new_password(≥8)}`. Revokes all refresh tokens. |

**TokenResponse:**
```json
{ "access_token": "...", "refresh_token": "...", "token_type": "bearer",
  "user_id": "uuid", "username": "...", "expires_in": 1800 }
```

### Languages  `/languages`
| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/languages` | ✓ | Returns list of active languages: `[{id, code, name, native_name, is_active}]` |

### Templates  `/templates`
| Method | Path | Auth | Description |
|---|---|---|---|
| GET    | `/templates` | ✓ | Query: `category?`, `only_favorites?`, `only_mine?`. Returns list. |
| POST   | `/templates` | ✓ | Create user template. Body: `{name, system_prompt, description?, default_response_language?, category?}`. |
| GET    | `/templates/{id}` | ✓ | Single template. |
| PUT    | `/templates/{id}` | ✓ | Update (own templates only). |
| DELETE | `/templates/{id}` | ✓ | Delete (own templates only). |
| POST   | `/templates/{id}/favorite` | ✓ | Add to favorites. |
| DELETE | `/templates/{id}/favorite` | ✓ | Remove from favorites. |

### Sessions  `/sessions`
| Method | Path | Auth | Description |
|---|---|---|---|
| POST   | `/sessions` | ✓ | Body: `{response_language, template_id?, title?, context_prompt?}`. Title defaults to `null` — auto-set from first message. |
| GET    | `/sessions` | ✓ | Query: `include_archived?`, `limit?`, `offset?`. Returns list with `message_count`. |
| GET    | `/sessions/{id}` | ✓ | Single session. |
| PUT    | `/sessions/{id}` | ✓ | Body: `{title?, context_prompt?, is_archived?}`. |
| DELETE | `/sessions/{id}` | ✓ | Hard delete. |

### Chat  `/chat`
| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/chat` | ✓ | Body: `{session_id, content, input_type("text"\|"voice"), audio_url?}`. Returns `ChatResponse`. |
| GET  | `/chat/{session_id}/messages` | ✓ | Query: `limit?(≤200)`, `offset?`. Returns messages ordered by `(created_at, id)`. |

**ChatResponse:**
```json
{ "user_message": {MessageResponse}, "assistant_message": {MessageResponse},
  "response_time_ms": 1234.5, "model_used": "ollama:gemma2:2b" }
```
Returns 502 if LLM fails — Flutter should show retry UI, message is NOT saved.

### Audio  `/audio`
| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/audio/stt` | ✓ | `multipart/form-data`: `file`(audio, max 25MB) + `language?`(form field). Returns `{text, language_detected}`. |
| POST | `/audio/tts` | ✓ | Body: `{text(≤5000 chars), language_code, slow?}`. Returns `audio/mpeg` bytes. |

STT accepts: `.mp3`, `.mp4`, `.wav`, `.m4a`, `.webm` (anything faster-whisper handles). TTS returns MP3.

## Flutter integration notes

- **Token storage:** store `refresh_token` in `flutter_secure_storage`, `access_token` in memory only.
- **Token refresh:** on 401 response, call `POST /auth/refresh` with stored refresh token, retry original request with new access token.
- **Logout:** call `POST /auth/logout` with `{refresh_token}` — works even when access token is expired.
- **Audio recording:** Flutter `record` package outputs `.m4a` by default — supported by STT.
- **TTS playback:** use `just_audio` or `audioplayers` with `AudioSource.uri` from a `data:audio/mpeg;base64,...` or temp file.
- **Session title:** `null` initially; auto-set by backend from first message content (first 50 chars). Flutter should display a placeholder (e.g. "New session") until title is populated.
- **Base URL (dev):** `http://10.0.2.2:8000` for Android emulator, `http://localhost:8000` for iOS simulator / web.
- **HTTPS:** required for production (Android blocks cleartext by default).
