# -*- coding: utf-8 -*-
"""
提示词版本管理服务
"""
from datetime import datetime
from typing import Optional, List, Dict

from sqlalchemy.orm import Session

from app.models.prompt import PromptVersion, PromptStatus


def list_prompts(
    db: Session,
    category: Optional[str] = None,
    status: Optional[str] = None,
) -> List[PromptVersion]:
    """列出提示词版本"""
    q = db.query(PromptVersion)
    if category:
        q = q.filter(PromptVersion.category == category)
    if status:
        q = q.filter(PromptVersion.status == status)
    return q.order_by(PromptVersion.updated_at.desc()).all()


def get_prompt(db: Session, prompt_id: int) -> Optional[PromptVersion]:
    """获取单个提示词"""
    return db.query(PromptVersion).filter(PromptVersion.id == prompt_id).first()


def create_prompt(
    db: Session,
    version_name: str,
    category: str,
    prompt_content: str,
    description: Optional[str] = None,
    changelog: Optional[str] = None,
    created_by: Optional[str] = None,
    auto_activate: bool = False,
) -> PromptVersion:
    """创建新提示词版本"""
    existing = db.query(PromptVersion).filter(
        PromptVersion.version_name == version_name
    ).first()
    if existing:
        raise ValueError(f"版本名称 {version_name} 已存在")

    prompt = PromptVersion(
        version_name=version_name,
        category=category,
        prompt_content=prompt_content,
        description=description,
        changelog=changelog,
        status=PromptStatus.ACTIVE.value if auto_activate else PromptStatus.DRAFT.value,
        is_active=auto_activate,
        created_by=created_by,
    )

    if auto_activate:
        # 将同分类的其他活跃版本取消
        _deactivate_others(db, category, exclude_id=None)

    db.add(prompt)
    db.commit()
    db.refresh(prompt)
    return prompt


def update_prompt(
    db: Session,
    prompt_id: int,
    prompt_content: Optional[str] = None,
    description: Optional[str] = None,
    changelog: Optional[str] = None,
) -> PromptVersion:
    """更新提示词内容 (仅 draft 版本可更新)"""
    prompt = get_prompt(db, prompt_id)
    if not prompt:
        raise ValueError(f"Prompt {prompt_id} not found")
    if prompt.status == PromptStatus.ARCHIVED.value:
        raise ValueError("已归档的版本不可编辑")

    if prompt_content is not None:
        prompt.prompt_content = prompt_content
    if description is not None:
        prompt.description = description
    if changelog is not None:
        prompt.changelog = changelog
    prompt.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(prompt)
    return prompt


def activate_prompt(db: Session, prompt_id: int) -> PromptVersion:
    """激活提示词版本 (同分类仅一个活跃)"""
    prompt = get_prompt(db, prompt_id)
    if not prompt:
        raise ValueError(f"Prompt {prompt_id} not found")

    _deactivate_others(db, prompt.category, exclude_id=prompt_id)

    prompt.status = PromptStatus.ACTIVE.value
    prompt.is_active = True
    prompt.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(prompt)
    return prompt


def archive_prompt(db: Session, prompt_id: int) -> PromptVersion:
    """归档提示词版本"""
    prompt = get_prompt(db, prompt_id)
    if not prompt:
        raise ValueError(f"Prompt {prompt_id} not found")

    prompt.status = PromptStatus.ARCHIVED.value
    prompt.is_active = False
    prompt.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(prompt)
    return prompt


def get_active_prompt(db: Session, category: str = "default") -> Optional[PromptVersion]:
    """获取某分类的当前活跃提示词"""
    return db.query(PromptVersion).filter(
        PromptVersion.category == category,
        PromptVersion.is_active == True,
    ).first()


def get_active_prompts_map(db: Session) -> Dict[str, str]:
    """获取所有活跃提示词 {category: prompt_content}"""
    prompts = db.query(PromptVersion).filter(
        PromptVersion.is_active == True,
    ).all()
    return {p.category: p.prompt_content for p in prompts}


def get_prompt_categories(db: Session) -> List[str]:
    """获取所有分类列表"""
    rows = db.query(PromptVersion.category).distinct().all()
    return [r[0] for r in rows]


def compare_prompts(db: Session, id1: int, id2: int) -> dict:
    """对比两个版本"""
    p1 = get_prompt(db, id1)
    p2 = get_prompt(db, id2)
    if not p1 or not p2:
        raise ValueError("Prompt not found")

    # 简单文本 diff
    import difflib
    diff = list(difflib.unified_diff(
        p1.prompt_content.splitlines(keepends=True),
        p2.prompt_content.splitlines(keepends=True),
        fromfile=p1.version_name,
        tofile=p2.version_name,
    ))

    return {
        "p1": {"id": p1.id, "version_name": p1.version_name, "status": p1.status},
        "p2": {"id": p2.id, "version_name": p2.version_name, "status": p2.status},
        "diff": "".join(diff),
        "same": p1.prompt_content == p2.prompt_content,
    }


def _deactivate_others(db: Session, category: str, exclude_id: Optional[int] = None):
    """将同分类其他版本取消激活"""
    q = db.query(PromptVersion).filter(
        PromptVersion.category == category,
        PromptVersion.is_active == True,
    )
    if exclude_id is not None:
        q = q.filter(PromptVersion.id != exclude_id)
    for p in q.all():
        p.is_active = False
        if p.status == PromptStatus.ACTIVE.value:
            p.status = PromptStatus.ARCHIVED.value
