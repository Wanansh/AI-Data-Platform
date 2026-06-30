# -*- coding: utf-8 -*-
"""
数据采集 API
文件上传、采集列表、全量重建、删除
"""
import os
import asyncio
import shutil
from typing import Optional
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, BackgroundTasks, Query
from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func

from app.config import get_settings
from app.models.database import get_db, get_session_local
from app.models.chat import IngestedDocument, KnowledgeChunk
from app.services.ingestion_pipeline import IngestionPipeline
from app.services.document_parser import SUPPORTED_EXTENSIONS

settings = get_settings()

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


def _safe_bg_task(name: str, fn):
    """
    安全执行后台任务，捕获所有异常（包括 CancelledError）。
    CancelledError 继承自 BaseException 而非 Exception，
    普通 try/except Exception 无法捕获。
    """
    try:
        fn()
    except asyncio.CancelledError:
        print(f"[Ingest BG] {name} 被取消 (CancelledError)")
    except Exception as e:
        print(f"[Ingest BG] {name} 失败: {e}")
        import traceback
        traceback.print_exc()


@router.post("/upload")
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: DBSession = Depends(get_db),
):
    """上传文件并触发采集管道（后台处理）"""
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(400, f"不支持的文件格式: {ext}。支持: {', '.join(SUPPORTED_EXTENSIONS)}")

    upload_dir = os.path.abspath(settings.ingest_upload_dir)
    os.makedirs(upload_dir, exist_ok=True)

    save_path = os.path.join(upload_dir, file.filename)
    with open(save_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    def _process_file():
        SessionLocal = get_session_local()
        session = SessionLocal()
        try:
            pipeline = IngestionPipeline(session)
            pipeline.ingest_file(save_path)
        except asyncio.CancelledError:
            print(f"[Ingest BG] 上传处理被取消: {save_path}")
        except Exception as e:
            print(f"[Ingest BG] 上传处理异常: {save_path}: {e}")
            import traceback
            traceback.print_exc()
        finally:
            session.close()

    background_tasks.add_task(_process_file)

    return {
        "message": f"文件 {file.filename} 已上传，后台处理中...",
        "filename": file.filename,
        "status": "processing",
    }


@router.get("/list")
def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Optional[str] = None,
    db: DBSession = Depends(get_db),
):
    """获取已采集文档列表"""
    query = db.query(IngestedDocument)
    if status:
        query = query.filter(IngestedDocument.status == status)

    total = query.count()
    items = (
        query.order_by(IngestedDocument.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": doc.id,
                "filename": doc.filename,
                "source_type": doc.source_type,
                "status": doc.status,
                "chunk_count": doc.chunk_count,
                "file_size": doc.file_size,
                "error_message": doc.error_message,
                "created_at": doc.created_at.isoformat() if doc.created_at else None,
                "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
            }
            for doc in items
        ],
    }


@router.get("/stats")
def get_ingest_stats(db: DBSession = Depends(get_db)):
    """采集统计信息"""
    total_docs = db.query(func.count(IngestedDocument.id)).scalar() or 0
    done_docs = db.query(func.count(IngestedDocument.id)).filter(IngestedDocument.status == "done").scalar() or 0
    failed_docs = db.query(func.count(IngestedDocument.id)).filter(IngestedDocument.status == "failed").scalar() or 0
    total_chunks = db.query(func.sum(IngestedDocument.chunk_count)).filter(IngestedDocument.status == "done").scalar() or 0
    doc_chunks = db.query(func.count(KnowledgeChunk.id)).filter(KnowledgeChunk.chunk_type == "document").scalar() or 0

    latest = db.query(IngestedDocument).order_by(IngestedDocument.updated_at.desc()).first()

    return {
        "total_documents": total_docs,
        "done_documents": done_docs,
        "failed_documents": failed_docs,
        "processing_documents": total_docs - done_docs - failed_docs,
        "total_chunks": int(total_chunks),
        "document_chunks_in_db": doc_chunks,
        "last_updated": latest.updated_at.isoformat() if latest and latest.updated_at else None,
        "watch_dir": os.path.abspath(settings.ingest_watch_dir),
        "watcher_enabled": settings.ingest_enable_watcher,
        "scheduler_enabled": settings.ingest_enable_scheduler,
        "scan_interval_minutes": settings.ingest_scan_interval_minutes,
    }


@router.get("/pipeline-status")
def get_pipeline_status(db: DBSession = Depends(get_db)):
    """管道各阶段文档计数"""
    stages = {}
    for stage in ["uploaded", "parsing", "cleaning", "splitting", "embedding", "done", "failed"]:
        count = db.query(func.count(IngestedDocument.id)).filter(
            IngestedDocument.pipeline_stage == stage
        ).scalar() or 0
        stages[stage] = count

    reviewing = db.query(func.count(IngestedDocument.id)).filter(
        IngestedDocument.staging_status == "pending_review"
    ).scalar() or 0
    approved = db.query(func.count(IngestedDocument.id)).filter(
        IngestedDocument.staging_status == "approved"
    ).scalar() or 0

    return {
        "pipeline_stages": stages,
        "in_review": reviewing,
        "approved": approved,
        "total_documents": sum(stages.values()),
    }


@router.get("/monitoring")
def get_monitoring(db: DBSession = Depends(get_db)):
    """监控面板数据"""
    # 最近变更的文档
    changed = db.query(IngestedDocument).filter(
        IngestedDocument.change_detected_at.isnot(None)
    ).order_by(IngestedDocument.change_detected_at.desc()).limit(10).all()

    # 处理中的文档
    processing = db.query(IngestedDocument).filter(
        IngestedDocument.status == "processing"
    ).order_by(IngestedDocument.updated_at.desc()).all()

    # 最近处理完成的文档
    recent = db.query(IngestedDocument).filter(
        IngestedDocument.status == "done"
    ).order_by(IngestedDocument.updated_at.desc()).limit(10).all()

    return {
        "watcher_enabled": settings.ingest_enable_watcher,
        "scheduler_enabled": settings.ingest_enable_scheduler,
        "scan_interval_minutes": settings.ingest_scan_interval_minutes,
        "watch_dir": os.path.abspath(settings.ingest_watch_dir),
        "recently_changed": [
            {"id": d.id, "filename": d.filename, "status": d.status,
             "pipeline_stage": d.pipeline_stage, "pipeline_progress": d.pipeline_progress,
             "change_detected_at": d.change_detected_at.isoformat() if d.change_detected_at else None}
            for d in changed
        ],
        "processing_docs": [
            {"id": d.id, "filename": d.filename, "pipeline_stage": d.pipeline_stage,
             "pipeline_progress": d.pipeline_progress, "status": d.status}
            for d in processing
        ],
        "recent_done": [
            {"id": d.id, "filename": d.filename, "chunk_count": d.chunk_count,
             "updated_at": d.updated_at.isoformat() if d.updated_at else None}
            for d in recent
        ],
    }


@router.post("/scan")
def trigger_scan(
    background_tasks: BackgroundTasks,
    incremental: bool = True,
    db: DBSession = Depends(get_db),
):
    """手动触发目录扫描"""
    watch_dir = os.path.abspath(settings.ingest_watch_dir)
    if not os.path.isdir(watch_dir):
        os.makedirs(watch_dir, exist_ok=True)

    def _scan():
        SessionLocal = get_session_local()
        session = SessionLocal()
        try:
            pipeline = IngestionPipeline(session)
            results = pipeline.ingest_directory(watch_dir, incremental=incremental)
            success = sum(1 for r in results if r.success)
            print(f"[Ingest Scan] Processed {len(results)} files, {success} succeeded")
        except asyncio.CancelledError:
            print(f"[Ingest BG] 扫描被取消: {watch_dir}")
        except Exception as e:
            print(f"[Ingest BG] 扫描异常: {e}")
            import traceback
            traceback.print_exc()
        finally:
            session.close()

    background_tasks.add_task(_scan)
    return {"message": "扫描任务已启动", "directory": watch_dir, "incremental": incremental}


@router.post("/rebuild")
def rebuild_knowledge(background_tasks: BackgroundTasks):
    """全量重建文档知识库"""
    def _rebuild():
        SessionLocal = get_session_local()
        session = SessionLocal()
        try:
            pipeline = IngestionPipeline(session)
            results = pipeline.rebuild_all()
            success = sum(1 for r in results if r.success)
            print(f"[Ingest Rebuild] {len(results)} files, {success} succeeded")
        except asyncio.CancelledError:
            print("[Ingest BG] 重建被取消")
        except Exception as e:
            print(f"[Ingest BG] 重建异常: {e}")
            import traceback
            traceback.print_exc()
        finally:
            session.close()

    background_tasks.add_task(_rebuild)
    return {"message": "全量重建任务已启动"}


@router.get("/{doc_id}/chunks")
def get_document_chunks(
    doc_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: DBSession = Depends(get_db),
):
    """获取某个文档的所有切片"""
    doc = db.query(IngestedDocument).filter(IngestedDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(404, "文档不存在")

    session_id = f"doc:{doc.file_hash}"
    query = db.query(KnowledgeChunk).filter(
        KnowledgeChunk.session_id == session_id,
        KnowledgeChunk.chunk_type == "document",
    ).order_by(KnowledgeChunk.id)

    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": chunk.id,
                "content": chunk.content_block,
                "chunk_index": (page - 1) * page_size + i,
                "char_count": len(chunk.content_block) if chunk.content_block else 0,
                "created_at": chunk.created_at.isoformat() if chunk.created_at else None,
            }
            for i, chunk in enumerate(items)
        ],
    }


@router.get("/{doc_id}")
def get_document_detail(doc_id: int, db: DBSession = Depends(get_db)):
    """获取单个文档的完整详情（含解析内容、清洗内容、元数据）"""
    doc = db.query(IngestedDocument).filter(IngestedDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(404, "文档不存在")
    return {
        "id": doc.id,
        "filename": doc.filename,
        "file_hash": doc.file_hash,
        "source_type": doc.source_type,
        "status": doc.status,
        "chunk_count": doc.chunk_count,
        "file_size": doc.file_size,
        "error_message": doc.error_message,
        "parsed_content": doc.parsed_content,
        "cleaned_content": doc.cleaned_content,
        "parsed_metadata": doc.parsed_metadata,
        "parsed_char_count": doc.parsed_char_count or 0,
        "cleaned_char_count": doc.cleaned_char_count or 0,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


@router.delete("/{doc_id}")
def delete_document(doc_id: int, db: DBSession = Depends(get_db)):
    """删除文档及其 chunks"""
    pipeline = IngestionPipeline(db)
    if not pipeline.delete_document(doc_id):
        raise HTTPException(404, "文档不存在")
    return {"message": "已删除", "id": doc_id}
