-- =============================================================
-- Language Assistant API v2 - Database Schema
-- PostgreSQL 14+
-- =============================================================
-- Thứ tự chạy: file này trước, rồi seed_languages.sql
-- Lệnh: psql -U <user> -d <dbname> -f schema_v2.sql
-- =============================================================

-- Extension UUID (cần cho gen_random_uuid)
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- =============================================================
-- 1. languages  (không có FK → tạo trước nhất)
-- =============================================================
CREATE TABLE IF NOT EXISTS languages (
    id          SERIAL PRIMARY KEY,
    code        VARCHAR(10)  UNIQUE NOT NULL,
    name        VARCHAR(50)  NOT NULL,
    native_name VARCHAR(50)  NOT NULL,
    is_active   BOOLEAN      NOT NULL DEFAULT TRUE
);

-- =============================================================
-- 2. users  (FK → languages)
-- =============================================================
CREATE TABLE IF NOT EXISTS users (
    id                 UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    username           VARCHAR(50)  UNIQUE NOT NULL,
    email              VARCHAR(100) UNIQUE NOT NULL,
    password_hash      VARCHAR(255) NOT NULL,
    full_name          VARCHAR(100),
    avatar_url         VARCHAR(500),
    preferred_language VARCHAR(10)  REFERENCES languages(code) ON DELETE SET NULL,
    is_active          BOOLEAN      NOT NULL DEFAULT TRUE,
    last_login_at      TIMESTAMPTZ,
    created_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- =============================================================
-- 3. refresh_tokens  (FK → users)
-- =============================================================
CREATE TABLE IF NOT EXISTS refresh_tokens (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash  VARCHAR(255) UNIQUE NOT NULL,
    device_info VARCHAR(255),
    expires_at  TIMESTAMPTZ  NOT NULL,
    revoked_at  TIMESTAMPTZ,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- =============================================================
-- 4. templates  (FK → users, languages)
-- =============================================================
CREATE TABLE IF NOT EXISTS templates (
    id                        UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    created_by                UUID         REFERENCES users(id) ON DELETE SET NULL,
    name                      VARCHAR(100) NOT NULL,
    description               TEXT,
    system_prompt             TEXT         NOT NULL,
    default_response_language VARCHAR(10)  NOT NULL DEFAULT 'vi' REFERENCES languages(code),
    category                  VARCHAR(30),
    is_system                 BOOLEAN      NOT NULL DEFAULT FALSE,
    is_active                 BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at                TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at                TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- =============================================================
-- 5. sessions  (FK → users, templates, languages)
-- =============================================================
CREATE TABLE IF NOT EXISTS sessions (
    id                UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID         NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    template_id       UUID         REFERENCES templates(id) ON DELETE SET NULL,
    -- title NULL = chưa đặt tên, sẽ tự động lấy từ tin nhắn đầu tiên
    title             VARCHAR(150),
    response_language VARCHAR(10)  NOT NULL REFERENCES languages(code),
    -- context_prompt: phần TÙY CHỈNH của user, KHÔNG lặp lại system_prompt của template
    context_prompt    TEXT,
    is_archived       BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- =============================================================
-- 6. messages  (FK → sessions)
-- =============================================================
CREATE TABLE IF NOT EXISTS messages (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id  UUID         NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role        VARCHAR(10)  NOT NULL,
    content     TEXT         NOT NULL,
    input_type  VARCHAR(10)  NOT NULL DEFAULT 'text',
    audio_url   VARCHAR(500),
    -- model_used: lưu provider thực sự trả lời, dùng cho báo cáo Chương 4
    model_used  VARCHAR(50),
    token_count INTEGER,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT messages_role_check
        CHECK (role IN ('user', 'assistant')),
    CONSTRAINT messages_input_type_check
        CHECK (input_type IN ('text', 'voice'))
);

-- =============================================================
-- 7. logs  (FK → users, sessions, messages — SET NULL khi xoá)
-- Bảng này là nguồn dữ liệu cho đánh giá Chương 4 khóa luận:
-- latency, tỉ lệ lỗi, Ollama vs Gemini, STT/TTS performance
-- =============================================================
CREATE TABLE IF NOT EXISTS logs (
    id                UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID        REFERENCES users(id)    ON DELETE SET NULL,
    session_id        UUID        REFERENCES sessions(id) ON DELETE SET NULL,
    message_id        UUID        REFERENCES messages(id) ON DELETE SET NULL,
    -- action_type: 'chat' | 'stt' | 'tts'
    action_type       VARCHAR(30) NOT NULL DEFAULT 'chat',
    model_used        VARCHAR(50),
    response_time_ms  FLOAT,
    prompt_tokens     INTEGER,
    completion_tokens INTEGER,
    success           BOOLEAN     NOT NULL DEFAULT TRUE,
    error_message     TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- =============================================================
-- 8. user_template_favorites  (junction: users × templates)
-- =============================================================
CREATE TABLE IF NOT EXISTS user_template_favorites (
    user_id     UUID        NOT NULL REFERENCES users(id)     ON DELETE CASCADE,
    template_id UUID        NOT NULL REFERENCES templates(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, template_id)
);

-- =============================================================
-- Indexes  (hiệu năng query thường gặp)
-- =============================================================
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user_id  ON refresh_tokens(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id        ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_updated_at     ON sessions(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_messages_session_id     ON messages(session_id);
CREATE INDEX IF NOT EXISTS idx_messages_created_at     ON messages(session_id, created_at, id);
CREATE INDEX IF NOT EXISTS idx_logs_user_id            ON logs(user_id);
CREATE INDEX IF NOT EXISTS idx_logs_session_id         ON logs(session_id);
CREATE INDEX IF NOT EXISTS idx_logs_action_type        ON logs(action_type);
CREATE INDEX IF NOT EXISTS idx_logs_created_at         ON logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_templates_is_active     ON templates(is_active) WHERE is_active = TRUE;
