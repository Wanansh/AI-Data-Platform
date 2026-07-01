# -*- coding: utf-8 -*-
"""
知识库同步 API
将内网数据中台的切片数据推送到公网客服项目的 Qdrant
"""
import threading
import uuid
import time as _time
from typing import List, Optional
from pydantic import BaseModel

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session as DBSession

from app.models.database import get_db
from app.models.user import User
from app.deps import get_current_user, require_admin
from app.services.qdrant_sync import (
    check_qdrant_configured,
    check_qdrant_connection,
    sync_knowledge_chunks,
    sync_rag_data,
)

router = APIRouter(prefix="/api/sync", tags=["sync"])

# 全局任务存储
_sync_tasks: dict = {}


class SyncConfig(BaseModel):
    """同步配置"""
    mode: str = "rag"  # rag（问答数据）| chunks（知识切片）
    full_sync: bool = True  # True=全量清空重建，False=增量追加
    categories: Optional[List[str]] = None
    include_custom: bool = True


@router.get("/qdrant/status")
def qdrant_status(user: User = Depends(get_current_user)):
    """
    检查远程 Qdrant 连接状态和集合信息
    用于前端展示同步目标状态
    """
    if not check_qdrant_configured():
        return {
            "configured": False,
            "message": "Qdrant 未配置，请在 .env 中设置 QDRANT_URL",
        }
    result = check_qdrant_connection()
    result["configured"] = True
    return result


@router.post("/qdrant/start")
def start_sync(
    config: SyncConfig,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """
    启动同步任务（后台执行）
    立即返回 task_id，前端轮询 /qdrant/progress/{task_id} 查看进度
    """
    if not check_qdrant_configured():
        raise HTTPException(status_code=400, detail="Qdrant 未配置")

    conn = check_qdrant_connection()
    if not conn.get("connected"):
        raise HTTPException(
            status_code=502,
            detail=f"无法连接 Qdrant: {conn.get('error', '未知错误')}",
        )

    # 预统计待同步数量（在主线程完成，避免子线程 DB session 问题）
    from app.models.chat import KnowledgeChunk, StagingConversation, CustomConversation

    if config.mode == "chunks":
        # chunks 模式已弃用：数据现已直接写入 Qdrant source collection，无需从 DB 同步
        total = db.query(KnowledgeChunk).count()
    else:
        total = db.query(StagingConversation).filter(
            StagingConversation.status == "approved"
        ).count()
        if config.include_custom:
            total += db.query(CustomConversation).filter(
                CustomConversation.is_active == True  # noqa: E712
            ).count()

    if total == 0:
        raise HTTPException(status_code=404, detail="没有可同步的数据")

    task_id = str(uuid.uuid4())[:8]
    task = {
        "id": task_id,
        "status": "running",
        "total": total,
        "completed": 0,
        "started_at": _time.time(),
        "config": config.dict(),
        "result": None,
        "error": None,
    }
    _sync_tasks[task_id] = task

    def _run_sync(task_ref, sync_config):
        from app.models.database import get_session_local

        SessionLocal = get_session_local()
        session = SessionLocal()
        try:
            def on_progress(completed, total):
                task_ref["completed"] = completed

            if sync_config.mode == "chunks":
                stats = sync_knowledge_chunks(
                    session,
                    full_sync=sync_config.full_sync,
                    on_progress=on_progress,
                )
            else:
                stats = sync_rag_data(
                    session,
                    full_sync=sync_config.full_sync,
                    categories=sync_config.categories,
                    include_custom=sync_config.include_custom,
                    on_progress=on_progress,
                )

            task_ref["result"] = {
                "total_source": stats.total_source,
                "upserted": stats.upserted,
                "skipped": stats.skipped,
                "failed": stats.failed,
                "elapsed_seconds": stats.elapsed_seconds,
                "errors": stats.errors[:5],
            }
            task_ref["status"] = "done"
        except Exception as e:
            task_ref["status"] = "error"
            task_ref["error"] = str(e)
        finally:
            session.close()

    thread = threading.Thread(
        target=_run_sync, args=(task, config), daemon=True
    )
    thread.start()

    return {
        "task_id": task_id,
        "total": total,
        "message": f"同步任务已启动（{config.mode} / {'全量' if config.full_sync else '增量'}），共 {total} 条数据",
    }


@router.get("/qdrant/progress/{task_id}")
def sync_progress(task_id: str, user: User = Depends(get_current_user)):
    """查询同步任务进度"""
    task = _sync_tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    elapsed = _time.time() - task["started_at"]
    completed = task["completed"]
    total = task["total"]

    eta = None
    if completed > 0 and task["status"] == "running":
        avg_time = elapsed / completed
        eta = round(avg_time * (total - completed))

    result = {
        "task_id": task_id,
        "status": task["status"],
        "total": total,
        "completed": completed,
        "elapsed_seconds": round(elapsed),
        "eta_seconds": eta,
    }

    if task["status"] == "done":
        result["result"] = task["result"]
    elif task["status"] == "error":
        result["error"] = task["error"]

    return result


@router.post("/qdrant/quick")
def quick_sync(
    config: SyncConfig,
    db: DBSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """
    同步执行（阻塞直到完成）
    适合数据量小（<500 条）时直接调用
    """
    if not check_qdrant_configured():
        raise HTTPException(status_code=400, detail="Qdrant 未配置")

    conn = check_qdrant_connection()
    if not conn.get("connected"):
        raise HTTPException(
            status_code=502,
            detail=f"无法连接 Qdrant: {conn.get('error', '未知错误')}",
        )

    if config.mode == "chunks":
        stats = sync_knowledge_chunks(db, full_sync=config.full_sync)
    else:
        stats = sync_rag_data(
            db,
            full_sync=config.full_sync,
            categories=config.categories,
            include_custom=config.include_custom,
        )

    return {
        "success": stats.failed == 0,
        "total_source": stats.total_source,
        "upserted": stats.upserted,
        "skipped": stats.skipped,
        "failed": stats.failed,
        "elapsed_seconds": stats.elapsed_seconds,
        "errors": stats.errors[:5],
    }
