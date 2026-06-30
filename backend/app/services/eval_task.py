# -*- coding:utf-8 -*-
"""
评测任务服务
任务编排、数据包导出、状态管理
"""
from datetime import datetime
from typing import List, Optional, Dict

from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func

from app.models.eval import (
    EvalTask, EvalTaskStatus,
    EvalProject, EvalDatasetVersion, EvalDatasetCase, EvalCaseStatus,
    KnowledgeBaseVersion,
)
from app.services import eval_dataset as ds_svc


def create_eval_task(
    db: DBSession,
    task_name: str,
    project_id: int,
    dataset_version_id: int,
    knowledge_version_id: int,
    eval_config: Optional[dict],
    sample_size: Optional[int],
    created_by: str,
) -> EvalTask:
    """创建评测任务"""
    task_name = task_name.strip()
    if not task_name:
        raise ValueError("任务名称不能为空")

    # 校验关联数据
    project = db.query(EvalProject).filter(EvalProject.id == project_id).first()
    if not project:
        raise ValueError("项目不存在")

    version = db.query(EvalDatasetVersion).filter(
        EvalDatasetVersion.id == dataset_version_id,
        EvalDatasetVersion.project_id == project_id,
    ).first()
    if not version:
        raise ValueError("测试集版本不存在或不属于该项目")

    kbv = db.query(KnowledgeBaseVersion).filter(KnowledgeBaseVersion.id == knowledge_version_id).first()
    if not kbv:
        raise ValueError("知识库版本不存在")
    if kbv.status != "ready":
        raise ValueError(f"知识库版本状态为 {kbv.status}，仅 ready 状态可关联")

    task = EvalTask(
        task_name=task_name,
        project_id=project_id,
        dataset_version_id=dataset_version_id,
        knowledge_version_id=knowledge_version_id,
        eval_config=eval_config or {},
        sample_size=sample_size,
        status=EvalTaskStatus.CREATED.value,
        created_by=created_by,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def get_eval_task(db: DBSession, task_id: int) -> Optional[EvalTask]:
    """获取任务详情"""
    return db.query(EvalTask).filter(EvalTask.id == task_id).first()


def get_task_detail(db: DBSession, task_id: int) -> Dict:
    """获取任务详情（含关联信息）"""
    task = get_eval_task(db, task_id)
    if not task:
        raise ValueError("任务不存在")

    # 关联信息
    project = db.query(EvalProject).filter(EvalProject.id == task.project_id).first()
    version = db.query(EvalDatasetVersion).filter(EvalDatasetVersion.id == task.dataset_version_id).first()
    kbv = db.query(KnowledgeBaseVersion).filter(KnowledgeBaseVersion.id == task.knowledge_version_id).first()

    # 用例统计
    total_cases = db.query(func.count(EvalDatasetCase.id)).filter(
        EvalDatasetCase.version_id == task.dataset_version_id,
        EvalDatasetCase.status == EvalCaseStatus.APPROVED.value,
    ).scalar() or 0

    # 结果统计
    from app.models.eval import EvalResult
    completed_cases = db.query(func.count(EvalResult.id)).filter(
        EvalResult.task_id == task_id,
    ).scalar() or 0

    return {
        "id": task.id,
        "task_name": task.task_name,
        "project_id": task.project_id,
        "project_name": project.name if project else None,
        "project_code": project.code if project else None,
        "dataset_version_id": task.dataset_version_id,
        "dataset_version": version.version if version else None,
        "dataset_title": version.title if version else None,
        "knowledge_version_id": task.knowledge_version_id,
        "knowledge_version_name": kbv.version_name if kbv else None,
        "knowledge_qdrant_collection": kbv.qdrant_collection if kbv else None,
        "eval_config": task.eval_config,
        "sample_size": task.sample_size,
        "status": task.status,
        "progress": task.progress,
        "total_cases": total_cases,
        "completed_cases": completed_cases,
        "started_at": task.started_at.isoformat() if task.started_at else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        "error_message": task.error_message,
        "created_by": task.created_by,
        "created_at": task.created_at.isoformat() if task.created_at else None,
    }


def list_eval_tasks(
    db: DBSession,
    project_id: Optional[int] = None,
    status: Optional[str] = None,
) -> List[EvalTask]:
    """任务列表"""
    query = db.query(EvalTask)
    if project_id:
        query = query.filter(EvalTask.project_id == project_id)
    if status:
        query = query.filter(EvalTask.status == status)
    return query.order_by(EvalTask.created_at.desc()).all()


def export_task_data(db: DBSession, task_id: int) -> Dict:
    """导出任务数据包，供外部评测引擎拉取"""
    task = get_eval_task(db, task_id)
    if not task:
        raise ValueError("任务不存在")

    # 导出测试集数据
    project = db.query(EvalProject).filter(EvalProject.id == task.project_id).first()
    version = db.query(EvalDatasetVersion).filter(EvalDatasetVersion.id == task.dataset_version_id).first()
    kbv = db.query(KnowledgeBaseVersion).filter(KnowledgeBaseVersion.id == task.knowledge_version_id).first()

    # 拉取已通过用例
    dataset = ds_svc.export_dataset(
        db,
        project_code=project.code,
        version_label=version.version,
        approved_only=True,
    )

    # 采样
    items = dataset["items"]
    if task.sample_size and task.sample_size < len(items):
        import random
        random.seed(42)  # 固定种子保证可复现
        items = random.sample(items, task.sample_size)

    return {
        "task_id": task.id,
        "task_name": task.task_name,
        "dataset": {
            "project": dataset["project"],
            "version": dataset["version"],
            "case_count": len(items),
            "items": items,
        },
        "knowledge_version": {
            "version_name": kbv.version_name,
            "qdrant_collection": kbv.qdrant_collection,
            "chunk_count": kbv.chunk_count,
        } if kbv else None,
        "eval_config": task.eval_config or {},
        "sample_size": task.sample_size,
        "created_at": task.created_at.isoformat() if task.created_at else None,
    }


def start_eval_task(db: DBSession, task_id: int) -> EvalTask:
    """标记任务为运行中（外部引擎拉取数据后调用）"""
    task = get_eval_task(db, task_id)
    if not task:
        raise ValueError("任务不存在")
    if task.status not in (EvalTaskStatus.CREATED.value,):
        raise ValueError(f"任务状态为 {task.status}，无法启动")

    task.status = EvalTaskStatus.RUNNING.value
    task.started_at = datetime.utcnow()
    task.progress = 0.0
    db.commit()
    db.refresh(task)
    return task


def cancel_eval_task(db: DBSession, task_id: int) -> EvalTask:
    """取消任务"""
    task = get_eval_task(db, task_id)
    if not task:
        raise ValueError("任务不存在")
    if task.status not in (EvalTaskStatus.CREATED.value, EvalTaskStatus.RUNNING.value):
        raise ValueError(f"任务状态为 {task.status}，无法取消")

    task.status = EvalTaskStatus.FAILED.value
    task.error_message = "手动取消"
    db.commit()
    db.refresh(task)
    return task


def delete_eval_task(db: DBSession, task_id: int) -> None:
    """删除任务"""
    task = get_eval_task(db, task_id)
    if not task:
        raise ValueError("任务不存在")
    db.delete(task)
    db.commit()
