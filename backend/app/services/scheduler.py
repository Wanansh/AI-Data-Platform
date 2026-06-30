# -*- coding: utf-8 -*-
"""
定时任务调度器
使用 APScheduler 定期增量扫描文档目录
"""
import os
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config import get_settings

settings = get_settings()

_scheduler: BackgroundScheduler | None = None


def _scan_job():
    """定时扫描任务：增量处理监控目录中的新文件"""
    try:
        from app.models.database import get_session_local
        from app.services.ingestion_pipeline import IngestionPipeline

        watch_dir = os.path.abspath(settings.ingest_watch_dir)
        if not os.path.isdir(watch_dir):
            return

        SessionLocal = get_session_local()
        db = SessionLocal()
        try:
            pipeline = IngestionPipeline(db)
            results = pipeline.ingest_directory(watch_dir, incremental=True)
            if results:
                success = sum(1 for r in results if r.success)
                print(f"[Scheduler] Scanned: {len(results)} files, {success} new ingested")
        finally:
            db.close()
    except Exception as e:
        print(f"[Scheduler] Scan job error: {e}")


def start_scheduler():
    """启动定时调度器"""
    global _scheduler

    if not settings.ingest_enable_scheduler:
        print("[Scheduler] Disabled by config")
        return

    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(
        _scan_job,
        trigger=IntervalTrigger(minutes=settings.ingest_scan_interval_minutes),
        id="ingest_scan",
        name="文档目录增量扫描",
        replace_existing=True,
    )
    _scheduler.start()
    print(f"[Scheduler] Started, scan every {settings.ingest_scan_interval_minutes} min")


def stop_scheduler():
    """停止调度器"""
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        print("[Scheduler] Stopped")
