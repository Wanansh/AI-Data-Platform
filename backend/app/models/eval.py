# -*- coding: utf-8 -*-
"""
评测集数据模型
支持多项目、版本管理、审批流程、评测任务、结果报告
"""
import enum
from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Boolean, ForeignKey, Index, JSON, Float,
)
from sqlalchemy.orm import relationship

from .database import Base

try:
    from sqlalchemy.dialects.postgresql import JSONB
    HAS_JSONB = True
except ImportError:
    JSONB = JSON
    HAS_JSONB = False

JsonType = JSONB if HAS_JSONB else JSON


class EvalCaseStatus(str, enum.Enum):
    """评测用例审批状态"""
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class EvalVersionStatus(str, enum.Enum):
    """评测集版本状态"""
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class RootCauseCategory(str, enum.Enum):
    """Badcase 根因分类"""
    PROMPT_ISSUE = "prompt_issue"           # 提示词问题
    CHUNKING_ISSUE = "chunking_issue"       # 切片策略问题
    RETRIEVAL_ISSUE = "retrieval_issue"     # 检索策略问题
    INDEXING_ISSUE = "indexing_issue"       # 向量化/索引问题
    KB_MISSING_ANSWER = "kb_missing_answer" # 知识库缺失答案
    FALSE_POSITIVE = "false_positive"       # 误判（评测低分但答案可接受）


class EvalProject(Base):
    """评测项目 / 产品线（热轧、冷轧、镀锌等）"""
    __tablename__ = "eval_projects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text)
    is_active = Column(Boolean, default=True, index=True)
    created_by = Column(String(100))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    versions = relationship("EvalDatasetVersion", back_populates="project", cascade="all, delete-orphan")


class EvalDatasetVersion(Base):
    """评测集版本（V1.0 / V1.1 / V1.2）"""
    __tablename__ = "eval_dataset_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("eval_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(String(20), nullable=False)
    title = Column(String(200))
    description = Column(Text)
    changelog = Column(Text)
    status = Column(String(20), default=EvalVersionStatus.DRAFT.value, index=True)
    parent_version_id = Column(Integer, ForeignKey("eval_dataset_versions.id"), nullable=True)
    case_count = Column(Integer, default=0)
    created_by = Column(String(100))
    published_by = Column(String(100))
    published_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    project = relationship("EvalProject", back_populates="versions")
    cases = relationship("EvalDatasetCase", back_populates="version", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_eval_version_project_version", "project_id", "version", unique=True),
    )


class EvalDatasetCase(Base):
    """评测用例"""
    __tablename__ = "eval_dataset_cases"

    id = Column(Integer, primary_key=True, autoincrement=True)
    version_id = Column(Integer, ForeignKey("eval_dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    question = Column(Text, nullable=False)
    ground_truth = Column(Text, nullable=False)
    expected_chunks = Column(JsonType, default=list)
    category = Column(String(50), default="spec_inquiry", index=True)
    source = Column(String(50), default="manual")
    status = Column(String(20), default=EvalCaseStatus.DRAFT.value, index=True)
    created_by = Column(String(100))
    reviewed_by = Column(String(100))
    review_notes = Column(Text)
    reviewed_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    version = relationship("EvalDatasetVersion", back_populates="cases")

    __table_args__ = (
        Index("idx_eval_case_version_status", "version_id", "status"),
    )


# ==================== 知识库版本管理 ====================


class KBVersionStatus(str, enum.Enum):
    """知识库版本状态"""
    BUILDING = "building"
    READY = "ready"
    ARCHIVED = "archived"
    FAILED = "failed"


class PromoteActionType(str, enum.Enum):
    """上线操作类型"""
    PROMOTE = "promote"
    ROLLBACK = "rollback"


class KnowledgeBaseVersion(Base):
    """知识库版本快照 - 管理不同时间点的知识库状态"""
    __tablename__ = "knowledge_base_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    version_name = Column(String(50), nullable=False, unique=True, index=True)  # V2025.01.15
    description = Column(Text)  # 版本说明
    snapshot_type = Column(String(20), default="manual")  # manual / scheduled
    chunk_count = Column(Integer, default=0)  # 该版本知识块数量
    build_config = Column(JsonType)  # 构建配置（时间范围、过滤规则等）
    status = Column(String(20), default=KBVersionStatus.BUILDING.value, index=True)  # building / ready / archived
    qdrant_collection = Column(String(100))  # Qdrant collection 名称（如 kb_v1）
    is_production = Column(Boolean, default=False, index=True)  # 是否为线上生产版本
    error_message = Column(Text)  # 构建失败时的错误信息
    created_by = Column(String(100))
    created_at = Column(DateTime, default=datetime.utcnow)
    ready_at = Column(DateTime)  # 构建完成时间
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 关系
    eval_tasks = relationship("EvalTask", back_populates="knowledge_version")

    __table_args__ = (
        Index("idx_kb_version_status", "status"),
    )


class PromoteHistory(Base):
    """知识库版本发布/回滚历史记录"""
    __tablename__ = "kb_promote_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    version_id = Column(Integer, ForeignKey("knowledge_base_versions.id"), nullable=False, index=True)
    previous_version_id = Column(Integer, ForeignKey("knowledge_base_versions.id"), nullable=True)
    action_type = Column(String(20), nullable=False)  # promote / rollback
    performed_by = Column(String(100))
    notes = Column(Text)
    performed_at = Column(DateTime, default=datetime.utcnow)

    version = relationship("KnowledgeBaseVersion", foreign_keys=[version_id])
    previous_version = relationship("KnowledgeBaseVersion", foreign_keys=[previous_version_id])


# ==================== 评测任务管理 ====================


class EvalTaskStatus(str, enum.Enum):
    """评测任务状态"""
    CREATED = "created"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class EvalTask(Base):
    """评测任务 - 关联测试集和知识库版本"""
    __tablename__ = "eval_tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_name = Column(String(200), nullable=False)
    project_id = Column(Integer, ForeignKey("eval_projects.id"), nullable=False, index=True)
    dataset_version_id = Column(Integer, ForeignKey("eval_dataset_versions.id"), nullable=False)
    knowledge_version_id = Column(Integer, ForeignKey("knowledge_base_versions.id"), nullable=False)

    # 配置
    eval_config = Column(JsonType)  # 评测配置（ragas参数、metrics等）
    sample_size = Column(Integer)  # 采样数量（可选，全量则NULL）

    # 状态
    status = Column(String(20), default=EvalTaskStatus.CREATED.value, index=True)
    progress = Column(Float, default=0.0)  # 进度百分比
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    error_message = Column(Text)  # 失败时的错误信息

    # 自动构建标记：为 True 时，评测完成后会触发自动发布/告警
    is_auto_build = Column(Boolean, default=False)

    # 元数据
    created_by = Column(String(100))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 关系
    project = relationship("EvalProject")
    dataset_version = relationship("EvalDatasetVersion")
    knowledge_version = relationship("KnowledgeBaseVersion", back_populates="eval_tasks")
    results = relationship("EvalResult", back_populates="task", cascade="all, delete-orphan")
    report = relationship(
        "EvalReport", back_populates="task", uselist=False,
        cascade="all, delete-orphan",
        foreign_keys="[EvalReport.task_id]",
    )

    __table_args__ = (
        Index("idx_eval_task_status", "status"),
        Index("idx_eval_task_project", "project_id"),
    )


# ==================== 评测结果 ====================


class EvalResult(Base):
    """评测结果 - 存储单个用例的评测指标"""
    __tablename__ = "eval_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, ForeignKey("eval_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    case_id = Column(Integer, ForeignKey("eval_dataset_cases.id"), nullable=False)

    # ragas 核心指标
    faithfulness = Column(Float)  # 忠实度 0-1
    answer_relevancy = Column(Float)  # 答案相关性 0-1
    context_relevancy = Column(Float)  # 上下文相关性 0-1
    context_precision = Column(Float)  # 上下文精确度 0-1
    answer_correctness = Column(Float)  # 答案正确性 0-1
    answer_similarity = Column(Float)  # 答案相似度 0-1

    # RAG 输出（用于追溯和分析）
    retrieved_chunks = Column(JsonType)  # RAG 检索到的片段列表
    generated_answer = Column(Text)  # 生成的答案
    latency_ms = Column(Integer)  # 响应耗时（毫秒）

    # 元数据
    raw_response = Column(JsonType)  # ragas 原始返回数据（用于调试）
    error_message = Column(Text)  # 错误信息（如果失败）
    created_at = Column(DateTime, default=datetime.utcnow)

    # Badcase 分析字段
    root_cause = Column(String(50), nullable=True, index=True)  # 根因分类
    is_false_positive = Column(Boolean, default=False)  # 误判标记
    reviewer_notes = Column(Text)  # 审核备注
    fix_suggestion = Column(Text)  # 修复建议
    reviewed_by = Column(String(100))  # 审核人
    reviewed_at = Column(DateTime)  # 审核时间

    # 关系
    task = relationship("EvalTask", back_populates="results")
    case = relationship("EvalDatasetCase")

    __table_args__ = (
        Index("idx_eval_result_task_case", "task_id", "case_id", unique=True),
    )


# ==================== 评测报告 ====================


class EvalReport(Base):
    """评测报告汇总 - 存储统计分析和可视化数据"""
    __tablename__ = "eval_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, ForeignKey("eval_tasks.id"), nullable=False, unique=True)

    # 汇总指标（平均值）
    avg_faithfulness = Column(Float)
    avg_answer_relevancy = Column(Float)
    avg_context_relevancy = Column(Float)
    avg_context_precision = Column(Float)
    avg_answer_correctness = Column(Float)
    avg_answer_similarity = Column(Float)
    avg_latency_ms = Column(Integer)

    # 统计数据
    total_cases = Column(Integer)
    success_cases = Column(Integer)
    failed_cases = Column(Integer)

    # 分布数据（用于可视化）
    score_distribution = Column(JsonType)  # 各指标的分数分布
    category_scores = Column(JsonType)  # 按用例分类的分数汇总

    # 对比数据（用于版本对比）
    baseline_task_id = Column(Integer, ForeignKey("eval_tasks.id"))  # 对比基准任务
    improvement_data = Column(JsonType)  # 相对基准的改进数据

    # Badcase 汇总
    badcase_summary = Column(JsonType)  # 根因分布 + 审核进度统计

    created_at = Column(DateTime, default=datetime.utcnow)

    # 关系
    task = relationship("EvalTask", back_populates="report", foreign_keys=[task_id])
    baseline_task = relationship("EvalTask", foreign_keys=[baseline_task_id])


# ==================== 自动构建配置 ====================


class AutoBuildConfig(Base):
    """自动构建 + 评测 + 发布配置（每个项目一条）"""
    __tablename__ = "auto_build_configs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("eval_projects.id"), nullable=False, unique=True, index=True)
    enabled = Column(Boolean, default=False)  # 是否启用
    cron_expression = Column(String(50), default="0 2 * * *")  # cron 表达式，默认每天凌晨 2 点
    regression_threshold = Column(Float, default=0.05)  # 允许的最大退化幅度（0.05 = 5%）
    min_regressed_metrics = Column(Integer, default=2)  # 至少几个指标退化才告警
    notify_email = Column(String(200))  # 告警通知邮箱（可选）
    last_run_at = Column(DateTime)  # 上次执行时间
    last_status = Column(String(50))  # 上次执行结果: success / regression / error
    last_message = Column(Text)  # 上次执行消息
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    project = relationship("EvalProject")
