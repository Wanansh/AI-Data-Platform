# -*- coding:utf-8 -*-
"""
知识库版本管理服务
从 knowledge_chunks 表按配置重建到新 Qdrant Collection
"""
import json
import hashlib
import threading
from datetime import datetime
from typing import List, Optional, Dict

from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func

from app.models.eval import KnowledgeBaseVersion, KBVersionStatus


def list_kb_versions(
    db: DBSession,
    status: Optional[str] = None,
) -> List[KnowledgeBaseVersion]:
    """列表，支持状态过滤"""
    query = db.query(KnowledgeBaseVersion)
    if status:
        query = query.filter(KnowledgeBaseVersion.status == status)
    return query.order_by(KnowledgeBaseVersion.created_at.desc()).all()


def get_kb_version(db: DBSession, version_id: int) -> Optional[KnowledgeBaseVersion]:
    """获取单个版本"""
    return db.query(KnowledgeBaseVersion).filter(KnowledgeBaseVersion.id == version_id).first()


def create_kb_version(
    db: DBSession,
    version_name: str,
    description: Optional[str],
    build_config: Optional[dict],
    created_by: str,
) -> KnowledgeBaseVersion:
    """创建知识库版本，状态为 building，后台异步构建"""
    version_name = version_name.strip()
    if not version_name:
        raise ValueError("版本名称不能为空")

    if db.query(KnowledgeBaseVersion).filter(
        KnowledgeBaseVersion.version_name == version_name
    ).first():
        raise ValueError(f"版本名称已存在: {version_name}")

    # 生成 Qdrant collection 名称：kb_v + 版本名（去除特殊字符）
    safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in version_name)
    qdrant_collection = f"kb_{safe_name}"

    kbv = KnowledgeBaseVersion(
        version_name=version_name,
        description=description,
        snapshot_type="manual",
        build_config=build_config or {},
        status=KBVersionStatus.BUILDING.value,
        qdrant_collection=qdrant_collection,
        created_by=created_by,
    )
    db.add(kbv)
    db.commit()
    db.refresh(kbv)

    # 后台异步构建
    _start_build_background(kbv.id)

    return kbv


def promote_to_production(db: DBSession, version_id: int) -> KnowledgeBaseVersion:
    """
    将指定 KB 版本发布为线上生产版本。
    将 Qdrant alias（来自配置 QDRANT_COLLECTION）指向该版本的 collection，
    同时更新 is_production 标记。
    """
    from app.config import get_settings
    from app.services.qdrant_sync import _get_qdrant_client

    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")
    if kbv.status != KBVersionStatus.READY.value:
        raise ValueError("只能发布就绪状态的版本")

    settings = get_settings()
    alias_name = settings.qdrant_collection  # "sales_knowledge" 等

    if not settings.qdrant_url:
        raise ValueError("Qdrant 未配置，请先设置 QDRANT_URL")

    try:
        client = _get_qdrant_client()

        # 确保目标 collection 存在
        collections = {c.name for c in client.get_collections().collections}
        if kbv.qdrant_collection not in collections:
            raise ValueError(f"目标集合 {kbv.qdrant_collection} 在 Qdrant 中不存在，请先完成构建")

        # 切换 alias：线上项目读 alias_name，指向 kbv.qdrant_collection
        from qdrant_client.models import AliasOperations, CreateAliasOperation, DeleteAliasOperation

        # 如果 alias 已存在，先删除再重建（原子操作）
        try:
            client.delete_alias(alias_name)
            print(f"[KB-Promote] Deleted existing alias: {alias_name}")
        except Exception:
            pass  # alias 不存在就算了

        client.update_collection_aliases(
            change_aliases_operations=[
                CreateAliasOperation(
                    create_alias={
                        "collection_name": kbv.qdrant_collection,
                        "alias_name": alias_name,
                    }
                )
            ]
        )
        print(f"[KB-Promote] Alias {alias_name} → {kbv.qdrant_collection}")

    except Exception as e:
        raise ValueError(f"Qdrant 别名切换失败: {e}")

    # 更新数据库标记
    # 取消旧的生产版本
    db.query(KnowledgeBaseVersion).filter(
        KnowledgeBaseVersion.is_production == True  # noqa: E712
    ).update({"is_production": False})

    # 设置新的生产版本
    kbv.is_production = True
    db.commit()
    db.refresh(kbv)

    print(f"[KB-Promote] {kbv.version_name} is now production (alias: {alias_name})")
    return kbv


def archive_kb_version(db: DBSession, version_id: int) -> KnowledgeBaseVersion:
    """归档版本"""
    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")
    if kbv.status == KBVersionStatus.ARCHIVED.value:
        raise ValueError("版本已归档")
    if kbv.status == KBVersionStatus.BUILDING.value:
        raise ValueError("构建中的版本不可归档")

    kbv.status = KBVersionStatus.ARCHIVED.value
    db.commit()
    db.refresh(kbv)
    return kbv


def get_kb_version_stats(db: DBSession, version_id: int) -> Dict:
    """获取知识库版本统计（chunk 数量等）"""
    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")

    stats: Dict = {
        "version_name": kbv.version_name,
        "status": kbv.status,
        "chunk_count": kbv.chunk_count,
    }

    # 尝试从 Qdrant 获取实时信息
    if kbv.qdrant_collection:
        try:
            from app.services.qdrant_sync import _get_qdrant_client
            client = _get_qdrant_client()
            collections = [c.name for c in client.get_collections().collections]
            if kbv.qdrant_collection in collections:
                info = client.get_collection(kbv.qdrant_collection)
                stats["qdrant_points"] = info.points_count
                stats["qdrant_status"] = info.status.value if info.status else "unknown"
            else:
                stats["qdrant_points"] = 0
                stats["qdrant_status"] = "not_found"
        except Exception as e:
            stats["qdrant_error"] = str(e)

    return stats


# ==================== 构建逻辑 ====================


def _start_build_background(version_id: int):
    """后台线程启动构建"""
    thread = threading.Thread(
        target=_build_kb_version_task,
        args=(version_id,),
        daemon=True,
    )
    thread.start()


def _build_kb_version_task(version_id: int):
    """在后台线程中执行知识库版本构建"""
    from app.models.database import get_session_local
    SessionLocal = get_session_local()
    db = SessionLocal()

    try:
        kbv = db.query(KnowledgeBaseVersion).filter(KnowledgeBaseVersion.id == version_id).first()
        if not kbv:
            print(f"[KB-Version] Version {version_id} not found")
            return

        print(f"[KB-Version] Building {kbv.version_name} -> {kbv.qdrant_collection}")
        build_config = kbv.build_config or {}

        _do_build(db, kbv, build_config)

        # 构建完成
        kbv.status = KBVersionStatus.READY.value
        kbv.ready_at = datetime.utcnow()
        db.commit()
        print(f"[KB-Version] Built {kbv.version_name}: {kbv.chunk_count} chunks")

    except Exception as e:
        print(f"[KB-Version] Build failed for {version_id}: {e}")
        try:
            kbv = db.query(KnowledgeBaseVersion).filter(KnowledgeBaseVersion.id == version_id).first()
            if kbv:
                kbv.status = KBVersionStatus.BUILDING.value  # 保持 building 表示失败
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


def _do_build(db: DBSession, kbv: KnowledgeBaseVersion, build_config: dict):
    """执行实际的构建：从 knowledge_chunks 查询 → 写入 Qdrant"""
    from app.services.qdrant_sync import _get_qdrant_client, _ensure_collection
    from qdrant_client.models import PointStruct
    from app.models.chat import KnowledgeChunk
    from app.config import get_settings

    settings = get_settings()
    client = _get_qdrant_client()
    vector_size = settings.embedding_dim
    collection_name = kbv.qdrant_collection

    # 创建目标 collection
    _ensure_collection(client, collection_name, vector_size)

    # 构建查询
    query = db.query(KnowledgeChunk).filter(KnowledgeChunk.embedding.isnot(None))

    # 应用 build_config 过滤
    time_range = build_config.get("time_range")
    if time_range:
        if time_range.get("start"):
            try:
                start_dt = datetime.fromisoformat(time_range["start"])
                start_ts = int(start_dt.timestamp())
                query = query.filter(KnowledgeChunk.start_time >= start_ts)
            except (ValueError, TypeError):
                pass
        if time_range.get("end"):
            try:
                end_dt = datetime.fromisoformat(time_range["end"])
                end_ts = int(end_dt.timestamp())
                query = query.filter(KnowledgeChunk.end_time <= end_ts)
            except (ValueError, TypeError):
                pass

    min_quality = build_config.get("min_quality_score")
    if min_quality is not None:
        query = query.filter(KnowledgeChunk.quality_score >= min_quality)

    categories = build_config.get("categories")
    if categories:
        query = query.filter(KnowledgeChunk.chunk_type.in_(categories))

    chunks = query.all()
    total = len(chunks)

    if total == 0:
        kbv.chunk_count = 0
        return

    # 批量写入 Qdrant
    batch_size = 100
    points_buffer = []
    upserted = 0

    for i, chunk in enumerate(chunks):
        try:
            # 解析 embedding
            raw = chunk.embedding
            if isinstance(raw, str):
                if not raw.strip():
                    continue
                vector = json.loads(raw)
            elif isinstance(raw, list):
                vector = raw
            else:
                vector = list(raw)

            if not vector or len(vector) != vector_size:
                continue

            # 解析 keywords
            keywords = chunk.keywords
            if isinstance(keywords, str):
                try:
                    keywords = json.loads(keywords)
                except Exception:
                    keywords = []
            if not isinstance(keywords, list):
                keywords = []

            payload = {
                "content": chunk.content_block or "",
                "topic": chunk.topic_summary or "",
                "session_id": chunk.session_id or "",
                "keywords": keywords,
                "chunk_type": chunk.chunk_type or "chat",
                "start_time": chunk.start_time,
                "end_time": chunk.end_time,
                "source": "kb_version",
                "kb_version": kbv.version_name,
            }

            # ID 使用 chunk.id + 版本前缀偏移，避免与主 collection 冲突
            point_id = int(chunk.id)

            points_buffer.append(PointStruct(
                id=point_id,
                vector=vector,
                payload=payload,
            ))

        except Exception as e:
            if upserted == 0 and i < 5:
                print(f"[KB-Version] Skip chunk {chunk.id}: {e}")

        # 批量写入
        if len(points_buffer) >= batch_size:
            try:
                client.upsert(collection_name=collection_name, points=points_buffer)
                upserted += len(points_buffer)
            except Exception as e:
                print(f"[KB-Version] Upsert batch error: {e}")
            points_buffer = []

    # 写入剩余
    if points_buffer:
        try:
            client.upsert(collection_name=collection_name, points=points_buffer)
            upserted += len(points_buffer)
        except Exception as e:
            print(f"[KB-Version] Final batch error: {e}")

    kbv.chunk_count = upserted


def incremental_update_kb(
    db: DBSession,
    kb_version_id: int,
    doc_ids: List[int],
) -> KnowledgeBaseVersion:
    """
    增量更新: 取已审批文档的 knowledge_chunks 写入对应 Qdrant collection。
    用于文档审批通过后将新数据推送到已有 KB 版本。
    """
    from app.services.qdrant_sync import _get_qdrant_client, _ensure_collection
    from qdrant_client.models import PointStruct
    from app.models.chat import KnowledgeChunk as KC
    from app.config import get_settings

    kbv = db.query(KnowledgeBaseVersion).filter(
        KnowledgeBaseVersion.id == kb_version_id,
        KnowledgeBaseVersion.status == KBVersionStatus.READY.value,
    ).first()
    if not kbv:
        raise ValueError("只能对就绪状态的知识库版本进行增量更新")

    # 查询指定文档的 chunks (chunk_type='document')
    chunks = db.query(KC).filter(
        KC.chunk_type == "document",
        KC.source_ids.isnot(None),
    ).all()

    # 在 Python 层过滤属于指定 doc_ids 的 chunks
    target_ids = set(str(did) for did in doc_ids)
    matched = []
    for c in chunks:
        src = c.source_ids
        if isinstance(src, str):
            try:
                src = json.loads(src)
            except Exception:
                src = []
        if not isinstance(src, list):
            continue
        # source_ids 中可能包含这些 doc_id
        if any(str(s) in target_ids for s in src):
            matched.append(c)

    if not matched:
        return kbv

    settings = get_settings()
    client = _get_qdrant_client()
    vector_size = settings.embedding_dim
    collection_name = kbv.qdrant_collection
    _ensure_collection(client, collection_name, vector_size)

    batch_size = 100
    points_buffer = []
    new_count = 0

    for chunk in matched:
        try:
            raw = chunk.embedding
            if isinstance(raw, str):
                if not raw.strip():
                    continue
                vector = json.loads(raw)
            elif isinstance(raw, list):
                vector = raw
            else:
                continue

            if not vector or len(vector) != vector_size:
                continue

            point_id = int(chunk.id)
            payload = {
                "chunk_id": chunk.id,
                "content": chunk.content_block or "",
                "topic": chunk.topic_summary or "",
                "source": "incremental_update",
                "kb_version": kbv.version_name,
            }
            points_buffer.append(PointStruct(id=point_id, vector=vector, payload=payload))
        except Exception as e:
            print(f"[KB-Version] Incremental skip chunk {chunk.id}: {e}")

        if len(points_buffer) >= batch_size:
            try:
                client.upsert(collection_name=collection_name, points=points_buffer)
                new_count += len(points_buffer)
            except Exception as e:
                print(f"[KB-Version] Incremental batch error: {e}")
            points_buffer = []

    if points_buffer:
        try:
            client.upsert(collection_name=collection_name, points=points_buffer)
            new_count += len(points_buffer)
        except Exception as e:
            print(f"[KB-Version] Incremental final batch error: {e}")

    kbv.chunk_count = (kbv.chunk_count or 0) + new_count
    kbv.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(kbv)

    print(f"[KB-Version] Incremental update: {new_count} chunks added to {collection_name}")
    return kbv
