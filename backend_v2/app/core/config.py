from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Cấu hình ứng dụng - đọc từ file .env.
    Tất cả các giá trị nhạy cảm (SECRET_KEY, GEMINI_API_KEY...) phải đặt trong .env
    """
    # Database
    DATABASE_URL: str

    # JWT
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # LLM mode: "ollama" hoặc "gemini"
    LLM_MODE: str = "ollama"

    # Ollama (Local LLM - mặc định)
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "gemma2:9b"
    OLLAMA_TIMEOUT: float = 60.0

    # Gemini (Cloud LLM - dự phòng)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-1.5-flash"

    # Tự động fallback sang Gemini nếu Ollama lỗi (yêu cầu GEMINI_API_KEY có)
    LLM_AUTO_FALLBACK: bool = True

    # Số lượng message tối đa load làm history khi gọi LLM
    CHAT_HISTORY_LIMIT: int = 20

    # Whisper (STT)
    WHISPER_MODEL: str = "base"  # tiny, base, small, medium, large

    # CORS - danh sách origin cho phép, ngăn cách bằng dấu phẩy
    CORS_ORIGINS: str = "*"

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True)


settings = Settings()
