from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DBSession
from sqlalchemy import or_, and_

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.template import Template
from app.models.user import User
from app.models.favorite import UserTemplateFavorite
from app.schemas.template import (
    TemplateResponse,
    CreateTemplateRequest,
    UpdateTemplateRequest,
)
from app.schemas.common import MessageResponse

router = APIRouter(prefix="/templates", tags=["Templates"])


def _to_response(template: Template, favorite_template_ids: set) -> TemplateResponse:
    return TemplateResponse(
        id=str(template.id),
        name=template.name,
        description=template.description,
        system_prompt=template.system_prompt,
        default_response_language=template.default_response_language,
        category=template.category,
        is_system=template.is_system,
        is_favorite=template.id in favorite_template_ids,
        created_at=template.created_at,
    )


@router.get("/", response_model=list[TemplateResponse])
def list_templates(
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    category: Optional[str] = Query(default=None, description="Lọc theo category"),
    only_favorites: bool = Query(default=False, description="Chỉ lấy templates đã favorite"),
    only_mine: bool = Query(default=False, description="Chỉ lấy templates do user tạo"),
):
    """
    Trả về:
    - Templates hệ thống (is_system=True) +
    - Templates của user hiện tại
    - Hỗ trợ filter theo category, favorites, mine
    """
    favorite_template_ids = {
        f.template_id
        for f in db.query(UserTemplateFavorite)
        .filter(UserTemplateFavorite.user_id == current_user.id)
        .all()
    }

    query = db.query(Template).filter(Template.is_active.is_(True))

    if only_mine:
        query = query.filter(Template.created_by == current_user.id)
    elif only_favorites:
        query = query.filter(Template.id.in_(favorite_template_ids))
    else:
        query = query.filter(
            or_(
                Template.is_system.is_(True),
                Template.created_by == current_user.id,
            )
        )

    if category:
        query = query.filter(Template.category == category)

    templates = query.order_by(Template.is_system.desc(), Template.name).all()

    return [_to_response(t, favorite_template_ids) for t in templates]


@router.get("/{template_id}", response_model=TemplateResponse)
def get_template(
    template_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    template = db.query(Template).filter(Template.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    # User chỉ xem được template hệ thống hoặc của chính mình
    if not template.is_system and template.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Cannot access this template")

    favorite_ids = {
        f.template_id
        for f in db.query(UserTemplateFavorite)
        .filter(UserTemplateFavorite.user_id == current_user.id)
        .all()
    }

    return _to_response(template, favorite_ids)


@router.post("/", response_model=TemplateResponse, status_code=201)
def create_template(
    body: CreateTemplateRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    template = Template(
        created_by=current_user.id,
        name=body.name,
        description=body.description,
        system_prompt=body.system_prompt,
        default_response_language=body.default_response_language,
        category=body.category,
        is_system=False,
    )
    db.add(template)
    db.commit()
    db.refresh(template)
    return _to_response(template, set())


@router.put("/{template_id}", response_model=TemplateResponse)
def update_template(
    template_id: str,
    body: UpdateTemplateRequest,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    template = db.query(Template).filter(Template.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    if template.is_system or template.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Cannot edit this template")

    if body.name is not None:
        template.name = body.name
    if body.description is not None:
        template.description = body.description
    if body.system_prompt is not None:
        template.system_prompt = body.system_prompt
    if body.default_response_language is not None:
        template.default_response_language = body.default_response_language
    if body.category is not None:
        template.category = body.category

    db.commit()
    db.refresh(template)

    favorite_ids = {
        f.template_id
        for f in db.query(UserTemplateFavorite)
        .filter(UserTemplateFavorite.user_id == current_user.id)
        .all()
    }

    return _to_response(template, favorite_ids)


@router.delete("/{template_id}", status_code=204)
def delete_template(
    template_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    template = db.query(Template).filter(Template.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    if template.is_system or template.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Cannot delete this template")

    db.delete(template)
    db.commit()


# ==========================================================
# Favorites
# ==========================================================
@router.post("/{template_id}/favorite", response_model=MessageResponse)
def add_favorite(
    template_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    template = db.query(Template).filter(Template.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    existing = (
        db.query(UserTemplateFavorite)
        .filter(
            UserTemplateFavorite.user_id == current_user.id,
            UserTemplateFavorite.template_id == template_id,
        )
        .first()
    )
    if existing:
        return MessageResponse(message="Already in favorites")

    fav = UserTemplateFavorite(user_id=current_user.id, template_id=template_id)
    db.add(fav)
    db.commit()
    return MessageResponse(message="Added to favorites")


@router.delete("/{template_id}/favorite", response_model=MessageResponse)
def remove_favorite(
    template_id: str,
    db: DBSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    db.query(UserTemplateFavorite).filter(
        UserTemplateFavorite.user_id == current_user.id,
        UserTemplateFavorite.template_id == template_id,
    ).delete()
    db.commit()
    return MessageResponse(message="Removed from favorites")
