# -*- coding: utf-8 -*-
"""
AIDataHub 后端主入口
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.config import get_settings
from app.models.database import get_engine, Base
# 导入所有模型以确保表被创建
from app.models.chat import RawChat, KnowledgeChunk, Session, Contact, LabeledConversation, StagingConversation, CustomConversation, IngestedDocument
from app.models.eval import (
    EvalProject, EvalDatasetVersion, EvalDatasetCase,
    KnowledgeBaseVersion, PromoteHistory, EvalTask, EvalResult, EvalReport,
    AutoBuildConfig,
)
from app.models.user import User
from app.models.prompt import PromptVersion
from app.routers import chats, search, export, filter, labeling, admin, custom, auth, ingest, sync, eval, prompt
from app.services.schema_sync import ensure_legacy_raw_chat_schema, ensure_ingested_document_content_columns, ensure_knowledge_base_version_production_column, ensure_kb_version_failed_fields, ensure_pgvector_removed, ensure_auto_build_tables
try:
    from app.services.file_watcher import start_file_watcher, stop_file_watcher
    from app.services.scheduler import start_scheduler, stop_scheduler
    _HAS_INGEST_SERVICES = True
except ImportError as e:
    print(f"[WARN] Ingest services unavailable: {e}")
    _HAS_INGEST_SERVICES = False
    def start_file_watcher(): pass
    def stop_file_watcher(): pass
    def start_scheduler(): pass
    def stop_scheduler(): pass

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # 启动时创建数据库表
    print("[INFO] Creating database tables...")
    try:
        engine = get_engine()
        Base.metadata.create_all(bind=engine)
        added_columns = ensure_legacy_raw_chat_schema(engine)
        if added_columns:
            print(f"[INFO] Patched legacy raw_chats columns: {', '.join(added_columns)}")
        added_doc_cols = ensure_ingested_document_content_columns(engine)
        if added_doc_cols:
            print(f"[INFO] Patched ingested_documents columns: {', '.join(added_doc_cols)}")
        added_kb_cols = ensure_knowledge_base_version_production_column(engine)
        if added_kb_cols:
            print(f"[INFO] Patched knowledge_base_versions columns: {', '.join(added_kb_cols)}")
        added_kb_failed = ensure_kb_version_failed_fields(engine)
        if added_kb_failed:
            print(f"[INFO] Patched kb version failed fields: {', '.join(added_kb_failed)}")
        auto_build_cols = ensure_auto_build_tables(engine)
        if auto_build_cols:
            print(f"[INFO] Patched auto-build fields: {', '.join(auto_build_cols)}")
        pgvector_removed = ensure_pgvector_removed(engine)
        if pgvector_removed:
            print(f"[INFO] Migrated knowledge_chunks for Qdrant-only: {', '.join(pgvector_removed)}")
        print("[INFO] Database tables ready")
    except Exception as e:
        print(f"[WARN] Database init failed: {e}")
        print("[INFO] Some features may not work without database")

    # 启动文件夹监控和定时任务
    try:
        start_file_watcher()
        start_scheduler()
    except Exception as e:
        print(f"[WARN] Ingestion services startup failed: {e}")

    # 启动自动构建调度器
    try:
        from app.services.auto_kb_pipeline import start_auto_build_scheduler
        start_auto_build_scheduler()
    except Exception as e:
        print(f"[WARN] Auto-build scheduler startup failed: {e}")

    yield

    # 关闭时清理
    stop_file_watcher()
    stop_scheduler()
    try:
        from app.services.auto_kb_pipeline import stop_auto_build_scheduler
        stop_auto_build_scheduler()
    except Exception:
        pass
    print("[INFO] Shutting down...")


# 创建应用
app = FastAPI(
    title="AIDataHub API",
    description="AI 数据中台 API",
    version="1.0.0",
    lifespan=lifespan
)

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 开发环境允许所有来源
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Tos-Key", "X-Total-Examples", "X-Total-Rows", "X-Total-Tags", "X-Format", "X-Knowledge-Items", "Content-Disposition"],
)

# 注册路由
app.include_router(chats.router)
app.include_router(search.router)
app.include_router(export.router)
app.include_router(filter.router)
app.include_router(labeling.router)
app.include_router(admin.router)
app.include_router(custom.router)
app.include_router(auth.router)
app.include_router(ingest.router)
app.include_router(sync.router)
app.include_router(eval.router)
app.include_router(prompt.router)


@app.get("/")
def root():
    """根路径"""
    return {
        "name": "AIDataHub API",
        "version": "1.0.0",
        "status": "running"
    }


@app.get("/health")
def health_check():
    """健康检查"""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug
    )
