from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DBSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.language import Language
from app.models.user import User
from app.schemas.language import LanguageResponse

router = APIRouter(prefix="/languages", tags=["Languages"])


@router.get("/", response_model=list[LanguageResponse])
def list_languages(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Trả về danh sách ngôn ngữ đang được hệ thống hỗ trợ"""
    langs = (
        db.query(Language)
        .filter(Language.is_active.is_(True))
        .order_by(Language.code)
        .all()
    )
    return [
        LanguageResponse(code=l.code, name=l.name, native_name=l.native_name)
        for l in langs
    ]
