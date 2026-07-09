# -*- coding: utf-8 -*-
"""
评测集管理 API
测试集管理 + 知识库版本 + 任务编排 + 结果汇聚 + 报告展示
"""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DBSession

from app.models.database import get_db
from app.models.user import User
from app.deps import get_current_user, require_admin
from app.services import eval_dataset as ds_svc
from app.services import kb_version as kb_svc
from app.services import eval_task as task_svc
from app.services import eval_result as result_svc
from app.services import eval_report as report_svc
from app.services import badcase as badcase_svc

router = APIRouter(prefix="/api/eval", tags=["eval"])


# ==================== Schemas ====================

class ProjectCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None


class ProjectResponse(BaseModel):
    id: int
    code: str
    name: str
    description: Optional[str]
    is_active: bool
    created_by: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class VersionCreate(BaseModel):
    version: str = Field(..., description="如 V1.2")
    title: Optional[str] = None
    description: Optional[str] = None
    changelog: Optional[str] = None
    parent_version_id: Optional[int] = None
    copy_parent_cases: bool = True


class VersionResponse(BaseModel):
    id: int
    project_id: int
    version: str
    title: Optional[str]
    description: Optional[str]
    changelog: Optional[str]
    status: str
    parent_version_id: Optional[int]
    case_count: int
    created_by: Optional[str]
    published_by: Optional[str]
    published_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class CaseCreate(BaseModel):
    question: str
    ground_truth: str
    expected_chunks: List[str] = Field(default_factory=list)
    category: str = "spec_inquiry"
    source: str = "manual"
    auto_submit: bool = False


class CaseUpdate(BaseModel):
    question: Optional[str] = None
    ground_truth: Optional[str] = None
    expected_chunks: Optional[List[str]] = None
    category: Optional[str] = None
    source: Optional[str] = None


class CaseReview(BaseModel):
    action: str = Field(..., description="approve 或 reject")
    review_notes: Optional[str] = None


class CaseResponse(BaseModel):
    id: int
    version_id: int
    question: str
    ground_truth: str
    expected_chunks: List[str]
    category: str
    source: str
    status: str
    created_by: Optional[str]
    reviewed_by: Optional[str]
    review_notes: Optional[str]
    reviewed_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


# --- 知识库版本 Schemas ---

class KBVersionCreate(BaseModel):
    version_name: str = Field(..., min_length=1, max_length=50, description="如 V2025.01")
    description: Optional[str] = None
    build_config: Optional[dict] = Field(default_factory=dict, description="构建配置：time_range, min_quality_score, categories 等")


class KBVersionResponse(BaseModel):
    id: int
    version_name: str
    description: Optional[str]
    snapshot_type: str
    chunk_count: int
    build_config: Optional[dict]
    status: str
    is_production: bool = False
    qdrant_collection: Optional[str]
    created_by: Optional[str]
    created_at: datetime
    ready_at: Optional[datetime]

    class Config:
        from_attributes = True


# --- 任务 Schemas ---

class EvalTaskCreate(BaseModel):
    task_name: str = Field(..., min_length=1, max_length=200)
    project_id: int
    dataset_version_id: int
    knowledge_version_id: int
    eval_config: Optional[dict] = Field(default_factory=dict, description="评测配置：metrics, llm_judge 等")
    sample_size: Optional[int] = Field(None, description="采样数量，null 表示全量")


class EvalTaskResponse(BaseModel):
    id: int
    task_name: str
    project_id: int
    dataset_version_id: int
    knowledge_version_id: int
    eval_config: Optional[dict]
    sample_size: Optional[int]
    status: str
    progress: float
    error_message: Optional[str]
    created_by: Optional[str]
    created_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]

    class Config:
        from_attributes = True


# --- 结果 Schemas ---

class ResultWrite(BaseModel):
    case_id: int
    faithfulness: Optional[float] = Field(None, ge=0, le=1)
    answer_relevancy: Optional[float] = Field(None, ge=0, le=1)
    context_relevancy: Optional[float] = Field(None, ge=0, le=1)
    context_precision: Optional[float] = Field(None, ge=0, le=1)
    answer_correctness: Optional[float] = Field(None, ge=0, le=1)
    answer_similarity: Optional[float] = Field(None, ge=0, le=1)
    retrieved_chunks: Optional[List[str]] = None
    generated_answer: Optional[str] = None
    latency_ms: Optional[int] = Field(None, ge=0)
    raw_response: Optional[dict] = None
    error_message: Optional[str] = None


class BatchResultWrite(BaseModel):
    results: List[ResultWrite]


class ResultResponse(BaseModel):
    id: int
    task_id: int
    case_id: int
    faithfulness: Optional[float]
    answer_relevancy: Optional[float]
    context_relevancy: Optional[float]
    context_precision: Optional[float]
    answer_correctness: Optional[float]
    answer_similarity: Optional[float]
    retrieved_chunks: Optional[list]
    generated_answer: Optional[str]
    latency_ms: Optional[int]
    error_message: Optional[str]
    # Badcase fields
    root_cause: Optional[str] = None
    is_false_positive: bool = False
    reviewer_notes: Optional[str] = None
    fix_suggestion: Optional[str] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


# --- Badcase Schemas ---

class BadcaseReviewRequest(BaseModel):
    root_cause: Optional[str] = None
    is_false_positive: bool = False
    reviewer_notes: Optional[str] = None
    fix_suggestion: Optional[str] = None


class BadcaseBatchReviewRequest(BaseModel):
    result_ids: List[int] = Field(..., min_length=1, max_length=500)
    root_cause: Optional[str] = None


class BadcasePromoteRequest(BaseModel):
    result_ids: List[int] = Field(..., min_length=1, max_length=500)
    target_version_id: int


class BadcaseDetailResponse(BaseModel):
    id: int
    task_id: int
    case_id: int
    question: Optional[str]
    ground_truth: Optional[str]
    expected_chunks: Optional[list]
    category: Optional[str]
    scores: dict
    avg_score: float
    metrics_below_threshold: int
    retrieved_chunks: Optional[list]
    generated_answer: Optional[str]
    latency_ms: Optional[int]
    error_message: Optional[str]
    root_cause: Optional[str]
    is_false_positive: bool
    reviewer_notes: Optional[str]
    fix_suggestion: Optional[str]
    reviewed_by: Optional[str]
    reviewed_at: Optional[str]
    created_at: Optional[str]

    class Config:
        from_attributes = True


# --- 报告 Schemas ---

class CompareRequest(BaseModel):
    task_ids: List[int] = Field(..., min_length=2, max_length=10)


def _case_to_response(case) -> CaseResponse:
    return CaseResponse(
        id=case.id,
        version_id=case.version_id,
        question=case.question,
        ground_truth=case.ground_truth,
        expected_chunks=case.expected_chunks or [],
        category=case.category,
        source=case.source,
        status=case.status,
        created_by=case.created_by,
        reviewed_by=case.reviewed_by,
        review_notes=case.review_notes,
        reviewed_at=case.reviewed_at,
        created_at=case.created_at,
    )


# ==================== 项目 ====================

@router.get("/projects", response_model=List[ProjectResponse])
def list_projects(db: DBSession = Depends(get_db)):
    return ds_svc.list_projects(db)


@router.post("/projects", response_model=ProjectResponse)
def create_project(
    data: ProjectCreate,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    try:
        return ds_svc.create_project(
            db,
            code=data.code,
            name=data.name,
            description=data.description,
            created_by=user.nickname or user.username,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==================== 版本 ====================

@router.get("/projects/{project_id}/versions", response_model=List[VersionResponse])
def list_versions(
    project_id: int,
    status: Optional[str] = Query(None),
    db: DBSession = Depends(get_db),
):
    return ds_svc.list_versions(db, project_id, status=status)


@router.post("/projects/{project_id}/versions", response_model=VersionResponse)
def create_version(
    project_id: int,
    data: VersionCreate,
    db: DBSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return ds_svc.create_version(
            db,
            project_id=project_id,
            version=data.version,
            title=data.title,
            description=data.description,
            changelog=data.changelog,
            created_by=user.nickname or user.username,
            parent_version_id=data.parent_version_id,
            copy_parent_cases=data.copy_parent_cases,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/versions/{version_id}/publish", response_model=VersionResponse)
def publish_version(
    version_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    try:
        return ds_svc.publish_version(db, version_id, published_by=user.nickname or user.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==================== 用例 ====================

@router.get("/versions/{version_id}/cases", response_model=List[CaseResponse])
def list_cases(
    version_id: int,
    status: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    db: DBSession = Depends(get_db),
):
    cases = ds_svc.list_cases(db, version_id, status=status, category=category)
    return [_case_to_response(c) for c in cases]


@router.post("/versions/{version_id}/cases", response_model=CaseResponse)
def create_case(
    version_id: int,
    data: CaseCreate,
    db: DBSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        case = ds_svc.create_case(
            db,
            version_id=version_id,
            question=data.question,
            ground_truth=data.ground_truth,
            expected_chunks=data.expected_chunks,
            category=data.category,
            source=data.source,
            created_by=user.nickname or user.username,
            auto_submit=data.auto_submit,
        )
        return _case_to_response(case)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/cases/{case_id}", response_model=CaseResponse)
def update_case(
    case_id: int,
    data: CaseUpdate,
    db: DBSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        case = ds_svc.update_case(
            db,
            case_id=case_id,
            question=data.question,
            ground_truth=data.ground_truth,
            expected_chunks=data.expected_chunks,
            category=data.category,
            source=data.source,
            editor=user.nickname or user.username,
            is_reviewer=user.role == "admin",
        )
        return _case_to_response(case)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/cases/{case_id}/submit", response_model=CaseResponse)
def submit_case(
    case_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        case = ds_svc.submit_case(db, case_id, submitter=user.nickname or user.username)
        return _case_to_response(case)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/cases/{case_id}/review", response_model=CaseResponse)
def review_case(
    case_id: int,
    data: CaseReview,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    try:
        case = ds_svc.review_case(
            db,
            case_id=case_id,
            action=data.action,
            reviewer=user.nickname or user.username,
            review_notes=data.review_notes,
        )
        return _case_to_response(case)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/reviews/pending", response_model=List[CaseResponse])
def pending_reviews(
    project_id: Optional[int] = Query(None),
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    cases = ds_svc.get_pending_reviews(db, project_id=project_id)
    return [_case_to_response(c) for c in cases]


# ==================== 评测引擎拉取接口 ====================

@router.get("/datasets/{project_code}/{version_label}")
def get_dataset_for_engine(
    project_code: str,
    version_label: str,
    approved_only: bool = Query(True),
    db: DBSession = Depends(get_db),
):
    """
    供独立评测执行引擎拉取测试集
    GET /api/eval/datasets/hot_rolling/V1.2
    """
    try:
        return ds_svc.export_dataset(db, project_code, version_label, approved_only=approved_only)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ==================== 知识库版本管理 ====================

@router.get("/kb-versions", response_model=List[KBVersionResponse])
def list_kb_versions(
    status: Optional[str] = Query(None),
    db: DBSession = Depends(get_db),
):
    return kb_svc.list_kb_versions(db, status=status)


@router.post("/kb-versions", response_model=KBVersionResponse)
def create_kb_version(
    data: KBVersionCreate,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    try:
        return kb_svc.create_kb_version(
            db,
            version_name=data.version_name,
            description=data.description,
            build_config=data.build_config,
            created_by=user.nickname or user.username,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/kb-versions/{version_id}", response_model=KBVersionResponse)
def get_kb_version(
    version_id: int,
    db: DBSession = Depends(get_db),
):
    kbv = kb_svc.get_kb_version(db, version_id)
    if not kbv:
        raise HTTPException(status_code=404, detail="版本不存在")
    return kbv


@router.post("/kb-versions/{version_id}/archive", response_model=KBVersionResponse)
def archive_kb_version(
    version_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    try:
        return kb_svc.archive_kb_version(db, version_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/kb-versions/{version_id}/promote", response_model=KBVersionResponse)
def promote_kb_version(
    version_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """发布知识库版本到线上生产环境（切换 Qdrant alias）"""
    try:
        return kb_svc.promote_to_production(db, version_id, performed_by=user.nickname or user.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/kb-versions/{version_id}/stats")
def get_kb_version_stats(
    version_id: int,
    db: DBSession = Depends(get_db),
):
    try:
        return kb_svc.get_kb_version_stats(db, version_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# --- 新增：回滚、删除、重试、取消、历史、清理 ---

@router.post("/kb-versions/{version_id}/rollback", response_model=KBVersionResponse)
def rollback_kb_version(
    version_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """回滚到指定历史版本（重新发布为生产版本）"""
    try:
        return kb_svc.rollback_to_version(db, version_id, performed_by=user.nickname or user.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/kb-versions/{version_id}")
def delete_kb_version(
    version_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """删除知识库版本（数据库记录 + Qdrant collection）"""
    try:
        return kb_svc.delete_kb_version(db, version_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/kb-versions/{version_id}/retry", response_model=KBVersionResponse)
def retry_kb_build(
    version_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """重试失败的构建"""
    try:
        return kb_svc.retry_build(db, version_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/kb-versions/{version_id}/cancel", response_model=KBVersionResponse)
def cancel_kb_build(
    version_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """取消正在构建的版本"""
    try:
        return kb_svc.cancel_build(db, version_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/kb-versions/promote-history")
def get_promote_history_route(
    version_id: Optional[int] = Query(None),
    db: DBSession = Depends(get_db),
):
    """获取发布/回滚历史"""
    return kb_svc.get_promote_history(db, version_id=version_id)


@router.post("/kb-versions/cleanup")
def cleanup_kb_versions_route(
    retention_days: int = Query(30, ge=1, le=365),
    keep_last_n: int = Query(3, ge=1, le=20),
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """清理旧的 Qdrant 集合和数据库记录"""
    return kb_svc.cleanup_kb_versions(db, retention_days=retention_days, keep_last_n=keep_last_n)


# ==================== 任务编排 ====================

@router.get("/tasks")
def list_eval_tasks(
    project_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    db: DBSession = Depends(get_db),
):
    tasks = task_svc.list_eval_tasks(db, project_id=project_id, status=status)
    # 返回详情格式
    result = []
    for t in tasks:
        result.append(task_svc.get_task_detail(db, t.id))
    return result


@router.post("/tasks", response_model=EvalTaskResponse)
def create_eval_task(
    data: EvalTaskCreate,
    db: DBSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return task_svc.create_eval_task(
            db,
            task_name=data.task_name,
            project_id=data.project_id,
            dataset_version_id=data.dataset_version_id,
            knowledge_version_id=data.knowledge_version_id,
            eval_config=data.eval_config,
            sample_size=data.sample_size,
            created_by=user.nickname or user.username,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/tasks/{task_id}")
def get_eval_task(
    task_id: int,
    db: DBSession = Depends(get_db),
):
    try:
        return task_svc.get_task_detail(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/tasks/{task_id}/data")
def export_task_data(
    task_id: int,
    db: DBSession = Depends(get_db),
):
    """导出任务数据包，供外部评测引擎拉取"""
    try:
        return task_svc.export_task_data(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/tasks/{task_id}/start", response_model=EvalTaskResponse)
def start_eval_task(
    task_id: int,
    db: DBSession = Depends(get_db),
):
    """外部引擎拉取数据后调用，标记任务为运行中"""
    try:
        return task_svc.start_eval_task(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/tasks/{task_id}/cancel", response_model=EvalTaskResponse)
def cancel_eval_task(
    task_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return task_svc.cancel_eval_task(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/tasks/{task_id}")
def delete_eval_task(
    task_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    try:
        task_svc.delete_eval_task(db, task_id)
        return {"message": "已删除"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ==================== 结果汇聚 ====================

@router.post("/tasks/{task_id}/results", response_model=ResultResponse)
def write_eval_result(
    task_id: int,
    data: ResultWrite,
    db: DBSession = Depends(get_db),
):
    """逐条回写评测结果"""
    try:
        return result_svc.write_result(
            db,
            task_id=task_id,
            case_id=data.case_id,
            faithfulness=data.faithfulness,
            answer_relevancy=data.answer_relevancy,
            context_relevancy=data.context_relevancy,
            context_precision=data.context_precision,
            answer_correctness=data.answer_correctness,
            answer_similarity=data.answer_similarity,
            retrieved_chunks=data.retrieved_chunks,
            generated_answer=data.generated_answer,
            latency_ms=data.latency_ms,
            raw_response=data.raw_response,
            error_message=data.error_message,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/tasks/{task_id}/results/batch")
def batch_write_eval_results(
    task_id: int,
    data: BatchResultWrite,
    db: DBSession = Depends(get_db),
):
    """批量回写评测结果"""
    try:
        results_list = [r.model_dump() for r in data.results]
        return result_svc.batch_write_results(db, task_id, results_list)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/tasks/{task_id}/results")
def list_eval_results(
    task_id: int,
    category: Optional[str] = Query(None),
    db: DBSession = Depends(get_db),
):
    results = result_svc.list_results(db, task_id, category=category)
    return [
        {
            "id": r.id,
            "task_id": r.task_id,
            "case_id": r.case_id,
            "faithfulness": r.faithfulness,
            "answer_relevancy": r.answer_relevancy,
            "context_relevancy": r.context_relevancy,
            "context_precision": r.context_precision,
            "answer_correctness": r.answer_correctness,
            "answer_similarity": r.answer_similarity,
            "retrieved_chunks": r.retrieved_chunks,
            "generated_answer": r.generated_answer,
            "latency_ms": r.latency_ms,
            "error_message": r.error_message,
            "root_cause": r.root_cause,
            "is_false_positive": r.is_false_positive,
            "reviewer_notes": r.reviewer_notes,
            "fix_suggestion": r.fix_suggestion,
            "reviewed_by": r.reviewed_by,
            "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in results
    ]


# --- Badcase 分析 ---

@router.get("/tasks/{task_id}/badcases")
def list_badcases(
    task_id: int,
    threshold: float = Query(0.6, ge=0, le=1),
    min_metrics: int = Query(3, ge=1, le=6),
    root_cause: Optional[str] = Query(None),
    reviewed: Optional[bool] = Query(None),
    db: DBSession = Depends(get_db),
):
    """列出低分结果"""
    results = badcase_svc.list_badcases(db, task_id, threshold, min_metrics, root_cause, reviewed)
    return [badcase_svc.get_badcase_detail(db, r.id) for r in results]


@router.get("/tasks/{task_id}/badcases/stats")
def get_badcase_stats(
    task_id: int,
    threshold: float = Query(0.6, ge=0, le=1),
    db: DBSession = Depends(get_db),
):
    """Badcase 汇总统计"""
    return badcase_svc.get_badcase_stats(db, task_id, threshold)


@router.post("/results/{result_id}/review")
def review_badcase(
    result_id: int,
    body: BadcaseReviewRequest,
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    """审核单条 Badcase"""
    try:
        result = badcase_svc.review_badcase(
            db, result_id,
            user=user.username,
            root_cause=body.root_cause,
            is_false_positive=body.is_false_positive,
            reviewer_notes=body.reviewer_notes,
            fix_suggestion=body.fix_suggestion,
        )
        return badcase_svc.get_badcase_detail(db, result.id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/results/batch-review")
def batch_review_badcases(
    body: BadcaseBatchReviewRequest,
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    """批量审核 Badcase"""
    updated = badcase_svc.batch_review_badcases(
        db, body.result_ids, user=user.username, root_cause=body.root_cause,
    )
    return {"updated": updated}


@router.post("/results/promote")
def promote_badcases(
    body: BadcasePromoteRequest,
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    """将 Badcase 回流为下一版本的测试用例"""
    result = badcase_svc.batch_promote_to_test_cases(
        db, body.result_ids, body.target_version_id, created_by=user.username,
    )
    return result


@router.get("/tasks/{task_id}/progress")
def get_task_progress(
    task_id: int,
    db: DBSession = Depends(get_db),
):
    try:
        return result_svc.get_task_progress(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ==================== 报告与对比分析 ====================

@router.get("/reports/{task_id}")
def get_eval_report(
    task_id: int,
    db: DBSession = Depends(get_db),
):
    try:
        return report_svc.get_report(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/reports/compare")
def compare_eval_reports(
    data: CompareRequest,
    db: DBSession = Depends(get_db),
):
    try:
        return report_svc.compare_tasks(db, data.task_ids)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/reports/trend")
def get_eval_trend(
    project_id: int = Query(...),
    metric: Optional[str] = Query(None),
    db: DBSession = Depends(get_db),
):
    try:
        return report_svc.get_trend(db, project_id, metric=metric)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/reports/{task_id}/regenerate")
def regenerate_eval_report(
    task_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    try:
        report = report_svc.generate_report(db, task_id)
        return report_svc.get_report(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==================== 自动构建配置 ====================

class AutoBuildConfigCreate(BaseModel):
    project_id: int
    enabled: bool = True
    cron_expression: str = Field(default="0 2 * * *", description="cron 表达式（分 时 日 月 周）")
    regression_threshold: float = Field(default=0.05, ge=0, le=1, description="允许的最大退化幅度")
    min_regressed_metrics: int = Field(default=2, ge=1, le=6, description="至少几个指标退化才告警")
    notify_email: Optional[str] = None


@router.get("/auto-build-configs")
def list_auto_build_configs(
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """列出所有自动构建配置"""
    from app.models.eval import AutoBuildConfig as ABCfg, EvalProject
    configs = db.query(ABCfg).all()
    return [
        {
            "id": c.id,
            "project_id": c.project_id,
            "project_name": db.query(EvalProject).filter(EvalProject.id == c.project_id).first().name if db.query(EvalProject).filter(EvalProject.id == c.project_id).first() else None,
            "enabled": c.enabled,
            "cron_expression": c.cron_expression,
            "regression_threshold": c.regression_threshold,
            "min_regressed_metrics": c.min_regressed_metrics,
            "notify_email": c.notify_email,
            "last_run_at": c.last_run_at.isoformat() if c.last_run_at else None,
            "last_status": c.last_status,
            "last_message": c.last_message,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in configs
    ]


@router.post("/auto-build-configs")
def create_auto_build_config(
    data: AutoBuildConfigCreate,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """创建自动构建配置（每个项目一条）"""
    from app.models.eval import AutoBuildConfig as ABCfg, EvalProject

    project = db.query(EvalProject).filter(EvalProject.id == data.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    existing = db.query(ABCfg).filter(ABCfg.project_id == data.project_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="该项目已有自动构建配置，请使用 PUT 更新")

    cfg = ABCfg(
        project_id=data.project_id,
        enabled=data.enabled,
        cron_expression=data.cron_expression,
        regression_threshold=data.regression_threshold,
        min_regressed_metrics=data.min_regressed_metrics,
        notify_email=data.notify_email,
    )
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return {"id": cfg.id, "project_id": cfg.project_id, "enabled": cfg.enabled, "message": "配置已创建"}


@router.put("/auto-build-configs/{config_id}")
def update_auto_build_config(
    config_id: int,
    data: AutoBuildConfigCreate,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """更新自动构建配置"""
    from app.models.eval import AutoBuildConfig as ABCfg

    cfg = db.query(ABCfg).filter(ABCfg.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="配置不存在")

    cfg.project_id = data.project_id
    cfg.enabled = data.enabled
    cfg.cron_expression = data.cron_expression
    cfg.regression_threshold = data.regression_threshold
    cfg.min_regressed_metrics = data.min_regressed_metrics
    cfg.notify_email = data.notify_email
    db.commit()
    db.refresh(cfg)
    return {"id": cfg.id, "enabled": cfg.enabled, "message": "配置已更新"}


@router.delete("/auto-build-configs/{config_id}")
def delete_auto_build_config(
    config_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """删除自动构建配置"""
    from app.models.eval import AutoBuildConfig as ABCfg

    cfg = db.query(ABCfg).filter(ABCfg.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="配置不存在")

    db.delete(cfg)
    db.commit()
    return {"message": "配置已删除"}


@router.post("/auto-build-configs/{config_id}/trigger")
def trigger_auto_build_now(
    config_id: int,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """手动触发一次自动构建（不等待定时）"""
    from app.models.eval import AutoBuildConfig as ABCfg, EvalProject
    from app.services.auto_kb_pipeline import _run_pipeline_async

    cfg = db.query(ABCfg).filter(ABCfg.id == config_id).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="配置不存在")

    project = db.query(EvalProject).filter(EvalProject.id == cfg.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="关联项目不存在")

    _run_pipeline_async(cfg.id, project.code)
    return {"message": f"已触发 {project.code} 的自动构建管道"}
