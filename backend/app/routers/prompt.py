# -*- coding: utf-8 -*-
"""
提示词管理 API
"""
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from app.models.database import get_db
from app.models.user import User
from app.deps import get_current_user, require_admin
from app.services import prompt as prompt_svc

router = APIRouter(prefix="/api/prompts", tags=["prompts"])


# ==================== Schemas ====================

class PromptCreate(BaseModel):
    version_name: str = Field(..., min_length=1, max_length=50, description="版本名称，如 V1.0")
    category: str = Field(default="default", max_length=50, description="场景分类")
    prompt_content: str = Field(..., min_length=1, description="提示词文本")
    description: Optional[str] = None
    changelog: Optional[str] = None
    auto_activate: bool = False


class PromptUpdate(BaseModel):
    prompt_content: Optional[str] = None
    description: Optional[str] = None
    changelog: Optional[str] = None


class PromptResponse(BaseModel):
    id: int
    version_name: str
    category: str
    prompt_content: str
    description: Optional[str]
    changelog: Optional[str]
    status: str
    is_active: bool
    created_by: Optional[str]
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


class CompareRequest(BaseModel):
    id1: int
    id2: int


# ==================== Endpoints ====================

@router.get("", response_model=List[PromptResponse])
def list_prompts(
    category: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: DBSession = Depends(get_db),
):
    return prompt_svc.list_prompts(db, category=category, status=status)


@router.post("", response_model=PromptResponse)
def create_prompt(
    body: PromptCreate,
    user: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    try:
        return prompt_svc.create_prompt(
            db,
            version_name=body.version_name,
            category=body.category,
            prompt_content=body.prompt_content,
            description=body.description,
            changelog=body.changelog,
            created_by=user.username,
            auto_activate=body.auto_activate,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/active")
def get_active_prompts(db: DBSession = Depends(get_db)):
    """获取所有活跃提示词 (供下游服务查询)"""
    return prompt_svc.get_active_prompts_map(db)


@router.get("/categories")
def get_categories(db: DBSession = Depends(get_db)):
    return prompt_svc.get_prompt_categories(db)


@router.get("/{prompt_id}", response_model=PromptResponse)
def get_prompt(prompt_id: int, db: DBSession = Depends(get_db)):
    prompt = prompt_svc.get_prompt(db, prompt_id)
    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")
    return prompt


@router.put("/{prompt_id}", response_model=PromptResponse)
def update_prompt(
    prompt_id: int,
    body: PromptUpdate,
    user: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    try:
        return prompt_svc.update_prompt(
            db, prompt_id,
            prompt_content=body.prompt_content,
            description=body.description,
            changelog=body.changelog,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{prompt_id}/activate", response_model=PromptResponse)
def activate_prompt(
    prompt_id: int,
    user: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    try:
        return prompt_svc.activate_prompt(db, prompt_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{prompt_id}/archive", response_model=PromptResponse)
def archive_prompt(
    prompt_id: int,
    user: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    try:
        return prompt_svc.archive_prompt(db, prompt_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/compare")
def compare_prompts(body: CompareRequest, db: DBSession = Depends(get_db)):
    try:
        return prompt_svc.compare_prompts(db, body.id1, body.id2)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
