# -*- coding:utf-8 -*-
"""
评测结果服务
逐条回写、进度更新、自动汇总
"""
import math
from datetime import datetime
from typing import List, Optional, Dict

from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func

from app.models.eval import (
    EvalResult, EvalTask, EvalTaskStatus, EvalTaskStatus,
    EvalDatasetCase, EvalCaseStatus,
    EvalReport,
)


# 指标字段名列表
METRIC_FIELDS = [
    "faithfulness", "answer_relevancy", "context_relevancy",
    "context_precision", "answer_correctness", "answer_similarity",
]


def write_result(
    db: DBSession,
    task_id: int,
    case_id: int,
    faithfulness: Optional[float] = None,
    answer_relevancy: Optional[float] = None,
    context_relevancy: Optional[float] = None,
    context_precision: Optional[float] = None,
    answer_correctness: Optional[float] = None,
    answer_similarity: Optional[float] = None,
    retrieved_chunks: Optional[List[str]] = None,
    generated_answer: Optional[str] = None,
    latency_ms: Optional[int] = None,
    raw_response: Optional[dict] = None,
    error_message: Optional[str] = None,
) -> EvalResult:
    """逐条写入结果，自动更新任务进度"""
    task = db.query(EvalTask).filter(EvalTask.id == task_id).first()
    if not task:
        raise ValueError("任务不存在")
    if task.status not in (EvalTaskStatus.RUNNING.value, EvalTaskStatus.CREATED.value):
        raise ValueError(f"任务状态为 {task.status}，不可写入结果")

    # 如果任务还是 created 状态，自动转为 running
    if task.status == EvalTaskStatus.CREATED.value:
        task.status = EvalTaskStatus.RUNNING.value
        task.started_at = datetime.utcnow()

    # 检查是否已有结果
    existing = db.query(EvalResult).filter(
        EvalResult.task_id == task_id,
        EvalResult.case_id == case_id,
    ).first()

    if existing:
        # 更新已有结果
        for field in METRIC_FIELDS:
            val = locals().get(field)
            if val is not None:
                setattr(existing, field, val)
        if retrieved_chunks is not None:
            existing.retrieved_chunks = retrieved_chunks
        if generated_answer is not None:
            existing.generated_answer = generated_answer
        if latency_ms is not None:
            existing.latency_ms = latency_ms
        if raw_response is not None:
            existing.raw_response = raw_response
        if error_message is not None:
            existing.error_message = error_message
        result = existing
    else:
        # 新建结果
        result = EvalResult(
            task_id=task_id,
            case_id=case_id,
            faithfulness=faithfulness,
            answer_relevancy=answer_relevancy,
            context_relevancy=context_relevancy,
            context_precision=context_precision,
            answer_correctness=answer_correctness,
            answer_similarity=answer_similarity,
            retrieved_chunks=retrieved_chunks,
            generated_answer=generated_answer,
            latency_ms=latency_ms,
            raw_response=raw_response,
            error_message=error_message,
        )
        db.add(result)

    db.commit()
    db.refresh(result)

    # 更新进度并检查是否完成
    _update_progress(db, task_id)
    _check_and_finalize(db, task_id)

    return result


def batch_write_results(db: DBSession, task_id: int, results: List[dict]) -> Dict:
    """批量写入结果"""
    written = 0
    errors = []

    for r in results:
        try:
            write_result(db, task_id, **r)
            written += 1
        except Exception as e:
            errors.append({"case_id": r.get("case_id"), "error": str(e)})

    return {"written": written, "errors": errors}


def _update_progress(db: DBSession, task_id: int):
    """更新任务进度百分比"""
    task = db.query(EvalTask).filter(EvalTask.id == task_id).first()
    if not task:
        return

    # 总用例数（该版本已通过用例）
    total = db.query(func.count(EvalDatasetCase.id)).filter(
        EvalDatasetCase.version_id == task.dataset_version_id,
        EvalDatasetCase.status == EvalCaseStatus.APPROVED.value,
    ).scalar() or 0

    if task.sample_size and task.sample_size < total:
        total = task.sample_size

    # 已有结果数
    completed = db.query(func.count(EvalResult.id)).filter(
        EvalResult.task_id == task_id,
    ).scalar() or 0

    if total > 0:
        task.progress = round(completed / total * 100, 1)
    else:
        task.progress = 0.0

    db.commit()


def _check_and_finalize(db: DBSession, task_id: int):
    """检查是否所有结果已写完，完成时自动生成报告，触发 auto-build 门禁"""
    task = db.query(EvalTask).filter(EvalTask.id == task_id).first()
    if not task or task.status != EvalTaskStatus.RUNNING.value:
        return

    # 总用例数
    total = db.query(func.count(EvalDatasetCase.id)).filter(
        EvalDatasetCase.version_id == task.dataset_version_id,
        EvalDatasetCase.status == EvalCaseStatus.APPROVED.value,
    ).scalar() or 0

    if task.sample_size and task.sample_size < total:
        total = task.sample_size

    # 已完成数
    completed = db.query(func.count(EvalResult.id)).filter(
        EvalResult.task_id == task_id,
    ).scalar() or 0

    if completed >= total and total > 0:
        task.status = EvalTaskStatus.COMPLETED.value
        task.completed_at = datetime.utcnow()
        task.progress = 100.0
        db.commit()

        # 自动生成报告
        from app.services.eval_report import generate_report
        try:
            report = generate_report(db, task_id)
            # 如果是 auto-build 任务，触发门禁检查
            if task.is_auto_build:
                report_dict = {
                    "metrics": {
                        "faithfulness": report.avg_faithfulness,
                        "answer_relevancy": report.avg_answer_relevancy,
                        "context_relevancy": report.avg_context_relevancy,
                        "context_precision": report.avg_context_precision,
                        "answer_correctness": report.avg_answer_correctness,
                        "answer_similarity": report.avg_answer_similarity,
                    },
                }
                from app.services.auto_kb_pipeline import handle_auto_build_completed
                handle_auto_build_completed(db, task_id, report_dict)
        except Exception as e:
            print(f"[EvalResult] Auto-generate report failed for task {task_id}: {e}")


def list_results(
    db: DBSession,
    task_id: int,
    category: Optional[str] = None,
) -> List[EvalResult]:
    """查询结果列表"""
    query = db.query(EvalResult).filter(EvalResult.task_id == task_id)
    if category:
        query = query.join(EvalDatasetCase).filter(EvalDatasetCase.category == category)
    return query.order_by(EvalResult.id.asc()).all()


def get_result_detail(db: DBSession, result_id: int) -> Optional[EvalResult]:
    """获取单条结果详情"""
    return db.query(EvalResult).filter(EvalResult.id == result_id).first()


def get_task_progress(db: DBSession, task_id: int) -> Dict:
    """查询任务进度"""
    task = db.query(EvalTask).filter(EvalTask.id == task_id).first()
    if not task:
        raise ValueError("任务不存在")

    total = db.query(func.count(EvalDatasetCase.id)).filter(
        EvalDatasetCase.version_id == task.dataset_version_id,
        EvalDatasetCase.status == EvalCaseStatus.APPROVED.value,
    ).scalar() or 0

    if task.sample_size and task.sample_size < total:
        total = task.sample_size

    completed = db.query(func.count(EvalResult.id)).filter(
        EvalResult.task_id == task_id,
    ).scalar() or 0

    failed = db.query(func.count(EvalResult.id)).filter(
        EvalResult.task_id == task_id,
        EvalResult.error_message.isnot(None),
    ).scalar() or 0

    return {
        "task_id": task_id,
        "status": task.status,
        "progress": task.progress,
        "total_cases": total,
        "completed_cases": completed,
        "failed_cases": failed,
    }


def get_failed_results(db: DBSession, task_id: int) -> List[EvalResult]:
    """获取失败的结果"""
    return db.query(EvalResult).filter(
        EvalResult.task_id == task_id,
        EvalResult.error_message.isnot(None),
    ).order_by(EvalResult.id.asc()).all()
