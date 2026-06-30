# -*- coding: utf-8 -*-
"""
Badcase 分析服务
筛选低分结果 -> 根因分类 -> 审核标注 -> 回流到下一版本测试集
"""
from datetime import datetime
from typing import Optional, List, Dict, Any

from sqlalchemy import func, and_, or_
from sqlalchemy.orm import Session

from app.models.eval import (
    EvalResult, EvalTask, EvalDatasetCase, EvalDatasetVersion,
    EvalCaseStatus, RootCauseCategory,
)

# 6 个 ragas 指标
METRIC_KEYS = [
    "faithfulness", "answer_relevancy", "context_relevancy",
    "context_precision", "answer_correctness", "answer_similarity",
]


def _count_below_threshold(result: EvalResult, threshold: float) -> int:
    """统计一条结果中有多少个指标低于阈值"""
    count = 0
    for key in METRIC_KEYS:
        v = getattr(result, key, None)
        if v is not None and v < threshold:
            count += 1
    return count


def list_badcases(
    db: Session,
    task_id: int,
    threshold: float = 0.6,
    min_metrics: int = 3,
    root_cause: Optional[str] = None,
    reviewed: Optional[bool] = None,
) -> List[EvalResult]:
    """
    查询低分结果
    - threshold: 指标低于此值视为低分
    - min_metrics: 至少 N 个指标低于阈值才列为 badcase
    - root_cause: 按根因筛选（可选）
    - reviewed: 是否已审核（可选）
    """
    results = db.query(EvalResult).filter(EvalResult.task_id == task_id).all()

    # 由于需要计算每个结果的指标数量，先全部取出再过滤
    badcases = []
    for r in results:
        # 跳过有错误的（单独处理）
        if r.error_message and all(getattr(r, k, None) is None for k in METRIC_KEYS):
            # 纯错误结果，无指标分数，也列为 badcase（如果请求包含）
            pass

        below_count = _count_below_threshold(r, threshold)
        if below_count < min_metrics:
            continue

        if root_cause and r.root_cause != root_cause:
            continue
        if reviewed is True and r.reviewed_at is None:
            continue
        if reviewed is False and r.reviewed_at is not None:
            continue

        badcases.append(r)

    # 按最差分数排序（平均分最低的在前）
    def avg_score(r: EvalResult) -> float:
        scores = [getattr(r, k) for k in METRIC_KEYS if getattr(r, k) is not None]
        return sum(scores) / len(scores) if scores else 0.0

    badcases.sort(key=avg_score)
    return badcases


def get_badcase_stats(
    db: Session,
    task_id: int,
    threshold: float = 0.6,
) -> Dict[str, Any]:
    """获取 Badcase 汇总统计"""
    badcases = list_badcases(db, task_id, threshold=threshold, min_metrics=1)

    total = len(badcases)
    reviewed_count = sum(1 for b in badcases if b.reviewed_at is not None)
    unreviewed_count = total - reviewed_count

    # 根因分布
    root_cause_dist: Dict[str, int] = {}
    for b in badcases:
        if b.root_cause:
            root_cause_dist[b.root_cause] = root_cause_dist.get(b.root_cause, 0) + 1

    # 误判统计
    false_positive_count = sum(1 for b in badcases if b.is_false_positive)

    return {
        "total_badcases": total,
        "reviewed_count": reviewed_count,
        "unreviewed_count": unreviewed_count,
        "review_progress": round(reviewed_count / total * 100, 1) if total > 0 else 0,
        "false_positive_count": false_positive_count,
        "root_cause_distribution": root_cause_dist,
        "threshold": threshold,
        "root_cause_options": [{"value": v.value, "label": _rc_label(v.value)} for v in RootCauseCategory],
    }


def review_badcase(
    db: Session,
    result_id: int,
    user: str,
    root_cause: Optional[str] = None,
    is_false_positive: bool = False,
    reviewer_notes: Optional[str] = None,
    fix_suggestion: Optional[str] = None,
) -> EvalResult:
    """审核单条 Badcase"""
    result = db.query(EvalResult).filter(EvalResult.id == result_id).first()
    if not result:
        raise ValueError(f"Result {result_id} not found")

    if root_cause is not None:
        result.root_cause = root_cause
    result.is_false_positive = is_false_positive
    if reviewer_notes is not None:
        result.reviewer_notes = reviewer_notes
    if fix_suggestion is not None:
        result.fix_suggestion = fix_suggestion
    result.reviewed_by = user
    result.reviewed_at = datetime.utcnow()

    db.commit()
    db.refresh(result)
    return result


def batch_review_badcases(
    db: Session,
    result_ids: List[int],
    user: str,
    root_cause: Optional[str] = None,
) -> int:
    """批量分配根因"""
    updated = 0
    for rid in result_ids:
        try:
            review_badcase(db, rid, user, root_cause=root_cause)
            updated += 1
        except ValueError:
            continue
    return updated


def promote_to_test_case(
    db: Session,
    result_id: int,
    target_version_id: int,
    created_by: str,
) -> EvalDatasetCase:
    """将一条 Badcase 及其标注信息回流为新版本测试用例"""
    result = db.query(EvalResult).filter(EvalResult.id == result_id).first()
    if not result:
        raise ValueError(f"Result {result_id} not found")

    # 获取原用例信息
    original_case = db.query(EvalDatasetCase).filter(
        EvalDatasetCase.id == result.case_id
    ).first()

    if not original_case:
        raise ValueError(f"Original case {result.case_id} not found")

    # 验证目标版本存在
    version = db.query(EvalDatasetVersion).filter(
        EvalDatasetVersion.id == target_version_id
    ).first()
    if not version:
        raise ValueError(f"Version {target_version_id} not found")

    # 构建新用例
    # 如果已经有人工修正的 ground_truth，用修正后的；否则沿用原始
    ground_truth = original_case.ground_truth
    # 如果有 badcase review 的修复建议，追加到 ground_truth
    if result.fix_suggestion:
        ground_truth = f"[原答案] {ground_truth}\n[修复建议] {result.fix_suggestion}"

    new_case = EvalDatasetCase(
        version_id=target_version_id,
        question=original_case.question,
        ground_truth=ground_truth,
        expected_chunks=original_case.expected_chunks,
        category=original_case.category,
        source="bad_case_reflux",
        status=EvalCaseStatus.PENDING_REVIEW.value,  # 回流用例需要人工复审
        created_by=created_by,
    )
    db.add(new_case)
    db.commit()
    db.refresh(new_case)

    # 更新版本 case_count
    approved_count = db.query(func.count(EvalDatasetCase.id)).filter(
        EvalDatasetCase.version_id == target_version_id,
        EvalDatasetCase.status == EvalCaseStatus.APPROVED.value,
    ).scalar() or 0
    version.case_count = approved_count
    db.commit()

    return new_case


def batch_promote_to_test_cases(
    db: Session,
    result_ids: List[int],
    target_version_id: int,
    created_by: str,
) -> Dict[str, Any]:
    """批量回流 Badcase 到目标版本"""
    promoted = 0
    errors = []
    for rid in result_ids:
        try:
            promote_to_test_case(db, rid, target_version_id, created_by)
            promoted += 1
        except ValueError as e:
            errors.append({"result_id": rid, "error": str(e)})
    return {"promoted": promoted, "errors": errors}


def get_badcase_detail(db: Session, result_id: int) -> Optional[Dict[str, Any]]:
    """获取 Badcase 详情（含关联用例信息）"""
    result = db.query(EvalResult).filter(EvalResult.id == result_id).first()
    if not result:
        return None

    case = db.query(EvalDatasetCase).filter(
        EvalDatasetCase.id == result.case_id
    ).first()

    scores = {}
    below_count = 0
    for k in METRIC_KEYS:
        v = getattr(result, k, None)
        scores[k] = v
        if v is not None and v < 0.6:
            below_count += 1

    return {
        "id": result.id,
        "task_id": result.task_id,
        "case_id": result.case_id,
        "question": case.question if case else None,
        "ground_truth": case.ground_truth if case else None,
        "expected_chunks": case.expected_chunks if case else None,
        "category": case.category if case else None,
        "scores": scores,
        "avg_score": round(sum(v for v in scores.values() if v is not None) / max(len([v for v in scores.values() if v is not None]), 1), 4),
        "metrics_below_threshold": below_count,
        "retrieved_chunks": result.retrieved_chunks,
        "generated_answer": result.generated_answer,
        "latency_ms": result.latency_ms,
        "error_message": result.error_message,
        "root_cause": result.root_cause,
        "is_false_positive": result.is_false_positive,
        "reviewer_notes": result.reviewer_notes,
        "fix_suggestion": result.fix_suggestion,
        "reviewed_by": result.reviewed_by,
        "reviewed_at": result.reviewed_at.isoformat() if result.reviewed_at else None,
        "created_at": result.created_at.isoformat() if result.created_at else None,
    }


def _rc_label(value: str) -> str:
    labels = {
        "prompt_issue": "提示词问题",
        "chunking_issue": "切片策略问题",
        "retrieval_issue": "检索策略问题",
        "indexing_issue": "向量化/索引问题",
        "kb_missing_answer": "知识库缺失答案",
        "false_positive": "误判",
    }
    return labels.get(value, value)
