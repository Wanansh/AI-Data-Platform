# -*- coding: utf-8 -*-
"""
提示词版本管理模型
"""
import enum
from datetime import datetime

from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, Index
from sqlalchemy.orm import relationship

from .database import Base


class PromptStatus(str, enum.Enum):
    """提示词版本状态"""
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class PromptVersion(Base):
    """提示词版本"""
    __tablename__ = "prompt_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    version_name = Column(String(50), nullable=False, unique=True, index=True)  # V1.0, V1.1-steel, etc.
    category = Column(String(50), default="default", index=True)  # 场景分类
    prompt_content = Column(Text, nullable=False)  # 提示词内容
    description = Column(Text)  # 版本说明
    changelog = Column(Text)  # 变更记录
    status = Column(String(20), default=PromptStatus.DRAFT.value, index=True)  # draft/active/archived
    is_active = Column(Boolean, default=False)  # 是否为该分类的活跃版本
    created_by = Column(String(100))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index("idx_prompt_category_active", "category", "is_active"),
    )
