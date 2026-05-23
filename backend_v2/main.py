"""
Entry point của ứng dụng FastAPI.
"""
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.routers import auth, languages, templates, sessions, chat, audio, vocabulary, stats

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown logic"""
    logger.info("Starting up Language Assistant API...")
    try:
        from app.services.audio_service import warmup_whisper
        await asyncio.to_thread(warmup_whisper)
        logger.info("Whisper model ready")
    except Exception as e:
        logger.warning(f"Whisper warmup failed (sẽ load lúc request đầu tiên): {e}")
    yield
    logger.info("Shutting down...")


app = FastAPI(
    title="Language Assistant API",
    description="Hệ thống trợ lý học ngoại ngữ trên thiết bị di động dựa trên LLM",
    version="2.0.0",
    lifespan=lifespan,
)


# ==========================================================
# Global exception handlers - trả về envelope nhất quán cho Flutter
# Format: {"error": {"code": "...", "message": "...", "details": ...}}
# ==========================================================
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": str(exc.status_code), "message": exc.detail}},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Invalid request data",
                "details": exc.errors(),
            }
        },
    )


# CORS - parse từ string CORS_ORIGINS trong config
cors_origins = (
    ["*"]
    if settings.CORS_ORIGINS == "*"
    else [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
)

# allow_credentials=True yêu cầu allow_origins KHÔNG được là "*"
allow_credentials = cors_origins != ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Đăng ký routers
app.include_router(auth.router)
app.include_router(languages.router)
app.include_router(templates.router)
app.include_router(sessions.router)
app.include_router(chat.router)
app.include_router(audio.router)
app.include_router(vocabulary.router)
app.include_router(stats.router)

# Mount static files để serve avatar uploads (và file upload khác sau này).
# Path relative tới cwd lúc chạy uvicorn (D:\AI-Assistant-Project\backend_v2\).
_uploads_dir = Path("uploads")
_uploads_dir.mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(_uploads_dir)), name="uploads")


@app.get("/", tags=["Root"])
def root():
    return {
        "name": "Language Assistant API",
        "version": "2.0.0",
        "docs": "/docs",
    }


@app.get("/health", tags=["Root"])
def health():
    """Health check endpoint - dùng cho monitoring"""
    return {"status": "ok"}
