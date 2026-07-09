# -*- coding: utf-8 -*-
"""
数据库旧表结构兼容修复
"""
from collections.abc import Iterable

from sqlalchemy import inspect, text


def get_missing_raw_chat_columns(existing_columns: Iterable[str]) -> list[tuple[str, str]]:
    """返回旧 raw_chats 表需要补齐的媒体相关字段。"""
    existing = set(existing_columns)
    required_columns = [
        ('msg_server_id', 'BIGINT'),
        ('voice_path', 'VARCHAR(300)'),
    ]
    return [(name, column_type) for name, column_type in required_columns if name not in existing]


def ensure_legacy_raw_chat_schema(engine) -> list[str]:
    """
    为旧版 raw_chats 表补齐后续代码依赖的字段。
    返回本次新增的列名列表。
    """
    inspector = inspect(engine)
    if 'raw_chats' not in inspector.get_table_names():
        return []

    existing_columns = [col['name'] for col in inspector.get_columns('raw_chats')]
    missing_columns = get_missing_raw_chat_columns(existing_columns)
    if not missing_columns:
        return []

    added_columns: list[str] = []
    with engine.connect() as conn:
        for column_name, column_type in missing_columns:
            conn.execute(text(f"ALTER TABLE raw_chats ADD COLUMN {column_name} {column_type}"))
            added_columns.append(column_name)

        conn.commit()

        existing_indexes = {idx['name'] for idx in inspect(engine).get_indexes('raw_chats')}
        if 'msg_server_id' in added_columns and 'ix_raw_chats_msg_server_id' not in existing_indexes:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_raw_chats_msg_server_id ON raw_chats(msg_server_id)"))
            conn.commit()

    return added_columns


def get_missing_ingested_document_columns(existing_columns: Iterable[str]) -> list[tuple[str, str]]:
    """返回 ingested_documents 表需要补齐的内容字段和管道追踪字段。"""
    existing = set(existing_columns)
    required_columns = [
        # 内容存储字段
        ('parsed_content', 'TEXT'),
        ('cleaned_content', 'TEXT'),
        ('parsed_metadata', 'JSONB'),
        ('parsed_char_count', 'INTEGER DEFAULT 0'),
        ('cleaned_char_count', 'INTEGER DEFAULT 0'),
        # 管道追踪字段
        ('pipeline_stage', "VARCHAR(30) DEFAULT 'uploaded'"),
        ('pipeline_progress', 'FLOAT DEFAULT 0.0'),
        ('staging_status', "VARCHAR(20) DEFAULT 'none'"),
        ('status_history', "JSONB DEFAULT '[]'"),
        ('last_checked_at', 'TIMESTAMP NULL'),
        ('change_detected_at', 'TIMESTAMP NULL'),
        ('previous_hash', 'VARCHAR(64)'),
    ]
    return [(name, column_type) for name, column_type in required_columns if name not in existing]


def ensure_ingested_document_content_columns(engine) -> list[str]:
    """
    为旧版 ingested_documents 表补齐内容存储字段。
    返回本次新增的列名列表。

    注意: DDL 操作设置了 lock_timeout=3s，如果表被其他事务锁定则快速失败，
    避免启动时无限期阻塞。
    """
    import logging
    logger = logging.getLogger(__name__)

    try:
        inspector = inspect(engine)
    except Exception as e:
        logger.warning(f"[schema_sync] inspect failed: {e}")
        return []

    if 'ingested_documents' not in inspector.get_table_names():
        return []

    try:
        existing_columns = [col['name'] for col in inspector.get_columns('ingested_documents')]
    except Exception as e:
        logger.warning(f"[schema_sync] get_columns failed (table may be locked): {e}")
        return []

    missing_columns = get_missing_ingested_document_columns(existing_columns)
    if not missing_columns:
        return []

    added_columns: list[str] = []
    with engine.connect() as conn:
        # 设置锁超时 3 秒，避免因其他事务持锁导致启动卡死
        try:
            conn.execute(text("SET LOCAL lock_timeout = '3s'"))
        except Exception:
            pass

        for column_name, column_type in missing_columns:
            try:
                conn.execute(text(f"ALTER TABLE ingested_documents ADD COLUMN IF NOT EXISTS {column_name} {column_type}"))
                added_columns.append(column_name)
            except Exception as e:
                logger.warning(
                    f"[schema_sync] Failed to add column {column_name} (table may be locked, will retry next startup): {e}"
                )
                conn.rollback()
                break

        if added_columns:
            try:
                conn.commit()
            except Exception:
                conn.rollback()
                logger.warning("[schema_sync] commit failed, columns will retry next startup")
                return []

    return added_columns


def ensure_knowledge_base_version_production_column(engine) -> list[str]:
    """为旧版 knowledge_base_versions 表补齐 is_production 字段。"""
    inspector = inspect(engine)
    if 'knowledge_base_versions' not in inspector.get_table_names():
        return []

    existing_columns = [col['name'] for col in inspector.get_columns('knowledge_base_versions')]
    if 'is_production' in existing_columns:
        return []

    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE knowledge_base_versions ADD COLUMN IF NOT EXISTS is_production BOOLEAN DEFAULT FALSE"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_kb_version_is_prod ON knowledge_base_versions(is_production)"))
            conn.commit()
            return ['is_production']
        except Exception as e:
            print(f"[schema_sync] Failed to add is_production to knowledge_base_versions: {e}")
            return []


def ensure_kb_version_failed_fields(engine) -> list[str]:
    """为 knowledge_base_versions 表补齐 error_message 字段。"""
    inspector = inspect(engine)
    if 'knowledge_base_versions' not in inspector.get_table_names():
        return []

    existing_columns = [col['name'] for col in inspector.get_columns('knowledge_base_versions')]
    added = []

    if 'error_message' not in existing_columns:
        with engine.connect() as conn:
            try:
                conn.execute(text("ALTER TABLE knowledge_base_versions ADD COLUMN IF NOT EXISTS error_message TEXT"))
                conn.commit()
                added.append('error_message')
            except Exception as e:
                print(f"[schema_sync] Failed to add error_message: {e}")

    return added


def ensure_pgvector_removed(engine) -> list[str]:
    """迁移：去掉 pgvector，删除 embedding 列、补充 quality_score 列。"""
    inspector = inspect(engine)
    if 'knowledge_chunks' not in inspector.get_table_names():
        return []

    existing_columns = [col['name'] for col in inspector.get_columns('knowledge_chunks')]
    result = []

    with engine.connect() as conn:
        try:
            conn.execute(text("SET LOCAL lock_timeout = '3s'"))
        except Exception:
            pass

        # 删除 embedding 列
        if 'embedding' in existing_columns:
            try:
                conn.execute(text("ALTER TABLE knowledge_chunks DROP COLUMN IF EXISTS embedding"))
                conn.commit()
                result.append('-embedding')
                print("[schema_sync] Dropped embedding column from knowledge_chunks (migrated to Qdrant)")
            except Exception as e:
                print(f"[schema_sync] Failed to drop embedding column: {e}")
                conn.rollback()

        # 补充 quality_score 列
        if 'quality_score' not in existing_columns:
            try:
                conn.execute(text("ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS quality_score FLOAT"))
                conn.commit()
                result.append('+quality_score')
            except Exception as e:
                print(f"[schema_sync] Failed to add quality_score: {e}")
                conn.rollback()

    return result


def ensure_auto_build_tables(engine) -> list[str]:
    """为 eval_tasks 和 auto_build_configs 补齐自动构建相关字段/表。"""
    inspector = inspect(engine)
    result = []

    # eval_tasks.is_auto_build
    if 'eval_tasks' in inspector.get_table_names():
        existing_columns = [col['name'] for col in inspector.get_columns('eval_tasks')]
        if 'is_auto_build' not in existing_columns:
            with engine.connect() as conn:
                try:
                    conn.execute(text("ALTER TABLE eval_tasks ADD COLUMN IF NOT EXISTS is_auto_build BOOLEAN DEFAULT FALSE"))
                    conn.commit()
                    result.append('eval_tasks.is_auto_build')
                except Exception as e:
                    print(f"[schema_sync] Failed to add is_auto_build: {e}")

    return result
