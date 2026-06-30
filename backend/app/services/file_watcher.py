# -*- coding: utf-8 -*-
"""
文件夹监控服务
使用 watchdog 检测指定目录下新增/修改的文件，自动触发采集管道
"""
import os
import threading
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileCreatedEvent, FileMovedEvent

from app.config import get_settings
from app.services.document_parser import is_supported_file

settings = get_settings()

_observer: Observer | None = None


class _IngestHandler(FileSystemEventHandler):
    """文件事件处理器：新文件创建/移入时触发采集"""

    def __init__(self):
        super().__init__()
        self._debounce_lock = threading.Lock()

    def on_created(self, event: FileCreatedEvent):
        if event.is_directory:
            return
        self._handle(event.src_path)

    def on_moved(self, event: FileMovedEvent):
        if event.is_directory:
            return
        self._handle(event.dest_path)

    def _handle(self, file_path: str):
        if not is_supported_file(file_path):
            return

        # 延迟处理：等待文件写入完成（避免读到半成品）
        import time
        time.sleep(1)

        if not os.path.exists(file_path):
            return

        print(f"[FileWatcher] Detected new file: {os.path.basename(file_path)}")

        # 在新线程中处理以避免阻塞 watchdog
        thread = threading.Thread(target=self._ingest, args=(file_path,), daemon=True)
        thread.start()

    def _ingest(self, file_path: str):
        try:
            from app.models.database import get_session_local
            from app.services.ingestion_pipeline import IngestionPipeline

            SessionLocal = get_session_local()
            db = SessionLocal()
            try:
                pipeline = IngestionPipeline(db)
                result = pipeline.ingest_file(file_path)
                if result.success:
                    print(f"[FileWatcher] Ingested: {result.filename} ({result.chunk_count} chunks)")
                else:
                    print(f"[FileWatcher] Failed: {result.filename} - {result.error}")
            finally:
                db.close()
        except Exception as e:
            print(f"[FileWatcher] Error processing {file_path}: {e}")


def start_file_watcher():
    """启动文件夹监控（非阻塞）"""
    global _observer

    if not settings.ingest_enable_watcher:
        print("[FileWatcher] Disabled by config")
        return

    watch_dir = os.path.abspath(settings.ingest_watch_dir)
    os.makedirs(watch_dir, exist_ok=True)

    _observer = Observer()
    _observer.schedule(_IngestHandler(), watch_dir, recursive=True)
    _observer.daemon = True
    _observer.start()
    print(f"[FileWatcher] Watching: {watch_dir}")


def stop_file_watcher():
    """停止文件夹监控"""
    global _observer
    if _observer:
        _observer.stop()
        _observer.join(timeout=5)
        _observer = None
        print("[FileWatcher] Stopped")
