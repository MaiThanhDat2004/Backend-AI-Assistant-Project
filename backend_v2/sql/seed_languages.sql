-- =============================================================
-- Seed dữ liệu ngôn ngữ mặc định
-- Chạy SAU schema_v2.sql
-- Lệnh: psql -U <user> -d <dbname> -f seed_languages.sql
-- =============================================================
-- Đề cương yêu cầu tối thiểu 10 ngôn ngữ

INSERT INTO languages (code, name, native_name, is_active) VALUES
    ('vi', 'Vietnamese',   'Tiếng Việt',   TRUE),
    ('en', 'English',      'English',       TRUE),
    ('ja', 'Japanese',     '日本語',          TRUE),
    ('ko', 'Korean',       '한국어',           TRUE),
    ('zh', 'Chinese',      '中文',            TRUE),
    ('fr', 'French',       'Français',      TRUE),
    ('de', 'German',       'Deutsch',       TRUE),
    ('es', 'Spanish',      'Español',       TRUE),
    ('it', 'Italian',      'Italiano',      TRUE),
    ('pt', 'Portuguese',   'Português',     TRUE),
    ('ru', 'Russian',      'Русский',       TRUE),
    ('th', 'Thai',         'ภาษาไทย',         TRUE)
ON CONFLICT (code) DO NOTHING;
