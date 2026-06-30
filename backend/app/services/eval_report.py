# -*- coding:utf-8 -*-
"""
评测报告服务
单任务报告、多任务对比、趋势分析
"""
from datetime import datetime
from typing import List, Optional, Dict

from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func

from app.models.eval import (
    EvalReport, EvalResult, EvalTask, EvalTaskStatus,
    EvalDatasetCase, EvalDatasetVersion, EvalProject,
)


METRIC_FIELDS = [
    "faithfulness", "answer_relevancy", "context_relevancy",
    "context_precision", "answer_correctness", "answer_similarity",
]

# 分数分布区间
SCORE_BINS = [
    (0.0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.0),
]
BIN_LABELS = ["0-0.2", "0.2-0.4", "0.4-0.6", "0.6-0.8", "0.8-1.0"]


def generate_report(db: DBSession, task_id: int) -> EvalReport:
    """生成/重新生成评测报告"""
    task = db.query(EvalTask).filter(EvalTask.id == task_id).first()
    if not task:
        raise ValueError("任务不存在")

    results = db.query(EvalResult).filter(EvalResult.task_id == task_id).all()
    if not results:
        raise ValueError("暂无结果数据，无法生成报告")

    # 1. 计算各指标平均值
    avg_metrics = {}
    for field in METRIC_FIELDS:
        values = [getattr(r, field) for r in results if getattr(r, field) is not None]
        avg_metrics[field] = round(sum(values) / len(values), 4) if values else None

    # 2. 计算平均耗时
    latencies = [r.latency_ms for r in results if r.latency_ms is not None]
    avg_latency = round(sum(latencies) / len(latencies)) if latencies else None

    # 3. 成功/失败数
    success_cases = sum(1 for r in results if not r.error_message)
    failed_cases = sum(1 for r in results if r.error_message)

    # 4. 分数分布
    score_distribution = {}
    for field in METRIC_FIELDS:
        dist = {label: 0 for label in BIN_LABELS}
        for r in results:
            val = getattr(r, field)
            if val is None:
                continue
            for i, (low, high) in enumerate(SCORE_BINS):
                if low <= val < high or (i == len(SCORE_BINS) - 1 and val == high):
                    dist[BIN_LABELS[i]] += 1
                    break
        score_distribution[field] = dist

    # 5. 按分类聚合
    category_scores = _compute_category_scores(db, task_id, results)

    # 写入/更新报告
    existing = db.query(EvalReport).filter(EvalReport.task_id == task_id).first()
    if existing:
        report = existing
    else:
        report = EvalReport(task_id=task_id)
        db.add(report)

    report.avg_faithfulness = avg_metrics.get("faithfulness")
    report.avg_answer_relevancy = avg_metrics.get("answer_relevancy")
    report.avg_context_relevancy = avg_metrics.get("context_relevancy")
    report.avg_context_precision = avg_metrics.get("context_precision")
    report.avg_answer_correctness = avg_metrics.get("answer_correctness")
    report.avg_answer_similarity = avg_metrics.get("answer_similarity")
    report.avg_latency_ms = avg_latency
    report.total_cases = len(results)
    report.success_cases = success_cases
    report.failed_cases = failed_cases
    report.score_distribution = score_distribution
    report.category_scores = category_scores

    db.commit()
    db.refresh(report)
    return report


def _compute_category_scores(db: DBSession, task_id: int, results: List[EvalResult]) -> Dict:
    """按用例分类聚合分数"""
    # 获取用例的分类信息
    case_ids = [r.case_id for r in results]
    if not case_ids:
        return {}

    cases = db.query(EvalDatasetCase).filter(EvalDatasetCase.id.in_(case_ids)).all()
    case_map = {c.id: c for c in cases}

    category_data: Dict[str, Dict] = {}
    for r in results:
        case = case_map.get(r.case_id)
        if not case:
            continue
        cat = case.category
        if cat not in category_data:
            category_data[cat] = {f: [] for f in METRIC_FIELDS}
        for field in METRIC_FIELDS:
            val = getattr(r, field)
            if val is not None:
                category_data[cat][field].append(val)

    # 计算每个分类的平均分
    category_scores = {}
    for cat, data in category_data.items():
        category_scores[cat] = {}
        for field in METRIC_FIELDS:
            values = data[field]
            category_scores[cat][field] = round(sum(values) / len(values), 4) if values else None

    return category_scores


def get_report(db: DBSession, task_id: int) -> Dict:
    """获取单任务报告"""
    report = db.query(EvalReport).filter(EvalReport.task_id == task_id).first()
    if not report:
        raise ValueError("报告不存在，请先生成报告")

    task = db.query(EvalTask).filter(EvalTask.id == task_id).first()

    return {
        "id": report.id,
        "task_id": report.task_id,
        "task_name": task.task_name if task else None,
        "metrics": {
            "faithfulness": report.avg_faithfulness,
            "answer_relevancy": report.avg_answer_relevancy,
            "context_relevancy": report.avg_context_relevancy,
            "context_precision": report.avg_context_precision,
            "answer_correctness": report.avg_answer_correctness,
            "answer_similarity": report.avg_answer_similarity,
        },
        "avg_latency_ms": report.avg_latency_ms,
        "total_cases": report.total_cases,
        "success_cases": report.success_cases,
        "failed_cases": report.failed_cases,
        "score_distribution": report.score_distribution,
        "category_scores": report.category_scores,
        "improvement_data": report.improvement_data,
        "baseline_task_id": report.baseline_task_id,
        "created_at": report.created_at.isoformat() if report.created_at else None,
    }


def compare_tasks(db: DBSession, task_ids: List[int]) -> Dict:
    """多任务对比"""
    if len(task_ids) < 2:
        raise ValueError("至少选择 2 个任务进行对比")

    tasks_data = []
    for tid in task_ids:
        report = db.query(EvalReport).filter(EvalReport.task_id == tid).first()
        task = db.query(EvalTask).filter(EvalTask.id == tid).first()
        if not report or not task:
            continue
        tasks_data.append({
            "id": tid,
            "task_name": task.task_name,
            "metrics": {
                "faithfulness": report.avg_faithfulness,
                "answer_relevancy": report.avg_answer_relevancy,
                "context_relevancy": report.avg_context_relevancy,
                "context_precision": report.avg_context_precision,
                "answer_correctness": report.avg_answer_correctness,
                "answer_similarity": report.avg_answer_similarity,
            },
            "avg_latency_ms": report.avg_latency_ms,
            "total_cases": report.total_cases,
            "success_cases": report.success_cases,
            "score_distribution": report.score_distribution,
            "category_scores": report.category_scores,
        })

    if len(tasks_data) < 2:
        raise ValueError("有效报告不足 2 个，无法对比")

    # 计算指标差异（第 1 个任务 vs 其余）
    baseline = tasks_data[0]
    diff = {}
    for field in METRIC_FIELDS:
        base_val = baseline["metrics"].get(field)
        values = []
        for td in tasks_data[1:]:
            val = td["metrics"].get(field)
            if val is not None:
                values.append(val)
        if base_val is not None and values:
            avg_other = round(sum(values) / len(values), 4)
            delta = round(avg_other - base_val, 4)
            pct_change = round(delta / base_val * 100, 1) if base_val != 0 else 0
            diff[field] = {"delta": delta, "pct_change": pct_change}

    # 分类对比
    category_comparison = _compare_category_scores(tasks_data)

    return {
        "tasks": tasks_data,
        "diff": diff,
        "category_comparison": category_comparison,
    }


def _compare_category_scores(tasks_data: List[Dict]) -> Dict:
    """分类分数对比"""
    all_categories = set()
    for td in tasks_data:
        cs = td.get("category_scores") or {}
        all_categories.update(cs.keys())

    comparison = {}
    for cat in sorted(all_categories):
        cat_data = {}
        for td in tasks_data:
            cs = td.get("category_scores") or {}
            cat_data[td["task_name"]] = cs.get(cat, {})
        comparison[cat] = cat_data

    return comparison


def get_trend(db: DBSession, project_id: int, metric: Optional[str] = None) -> Dict:
    """按项目获取指标趋势"""
    project = db.query(EvalProject).filter(EvalProject.id == project_id).first()
    if not project:
        raise ValueError("项目不存在")

    # 查询该项目所有已完成任务
    tasks = db.query(EvalTask).filter(
        EvalTask.project_id == project_id,
        EvalTask.status == EvalTaskStatus.COMPLETED.value,
    ).order_by(EvalTask.completed_at.asc()).all()

    if not tasks:
        return {"project_id": project_id, "trend": []}

    trend = []
    metrics_to_include = [metric] if metric else METRIC_FIELDS

    for task in tasks:
        report = db.query(EvalReport).filter(EvalReport.task_id == task.id).first()
        if not report:
            continue

        point = {
            "task_id": task.id,
            "task_name": task.task_name,
            "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        }
        for m in metrics_to_include:
            point[m] = getattr(report, f"avg_{m}", None)
        trend.append(point)

    return {
        "project_id": project_id,
        "project_name": project.name,
        "metric": metric,
        "trend": trend,
    }
