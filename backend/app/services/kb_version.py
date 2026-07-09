# -*- coding:utf-8 -*-
"""
知识库版本管理服务
从 knowledge_chunks 表按配置重建到新 Qdrant Collection
支持版本发布、回滚、归档、删除、清理
"""
import json
import hashlib
import threading
from datetime import datetime, timedelta
from typing import List, Optional, Dict

from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func

from app.models.eval import KnowledgeBaseVersion, KBVersionStatus, PromoteHistory, PromoteActionType

# 构建取消信号
_cancel_events: dict[int, threading.Event] = {}
_cancel_lock = threading.Lock()


# ==================== 查询 ====================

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


def get_promote_history(
    db: DBSession,
    version_id: Optional[int] = None,
) -> List[dict]:
    """获取发布/回滚历史"""
    query = db.query(PromoteHistory).order_by(PromoteHistory.performed_at.desc())
    if version_id:
        query = query.filter(PromoteHistory.version_id == version_id)

    records = query.all()
    return [
        {
            "id": r.id,
            "version_id": r.version_id,
            "version_name": r.version.version_name if r.version else None,
            "previous_version_id": r.previous_version_id,
            "action_type": r.action_type,
            "performed_by": r.performed_by,
            "notes": r.notes,
            "performed_at": r.performed_at.isoformat() if r.performed_at else None,
        }
        for r in records
    ]


def get_kb_version_stats(db: DBSession, version_id: int) -> Dict:
    """获取知识库版本统计（chunk 数量等）"""
    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")

    stats: Dict = {
        "version_name": kbv.version_name,
        "status": kbv.status,
        "chunk_count": kbv.chunk_count,
        "error_message": kbv.error_message,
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


# ==================== 创建 & 生命周期 ====================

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


# ==================== 发布 & 回滚 ====================

def _do_promote(db: DBSession, kbv: KnowledgeBaseVersion):
    """内部：切换 Qdrant alias 到指定版本的 collection（原子操作，无空窗期），更新 DB 标记"""
    from app.config import get_settings
    from app.services.qdrant_sync import _get_qdrant_client
    from qdrant_client.models import CreateAliasOperation, DeleteAliasOperation

    settings = get_settings()
    alias_name = settings.qdrant_collection

    if not settings.qdrant_url:
        raise ValueError("Qdrant 未配置，请先设置 QDRANT_URL")

    client = _get_qdrant_client()

    # 确保目标 collection 存在
    collections = {c.name for c in client.get_collections().collections}
    if kbv.qdrant_collection not in collections:
        raise ValueError(f"目标集合 {kbv.qdrant_collection} 在 Qdrant 中不存在，请先完成构建")

    # 原子切换 alias：一次 update_collection_aliases 同时删旧 + 建新
    # Qdrant 服务端保证这两步原子执行，不会出现 alias 空窗期
    operations = []
    try:
        aliases_info = client.get_collection_aliases()
        if any(a.alias_name == alias_name for a in aliases_info.aliases):
            operations.append(
                DeleteAliasOperation(delete_alias={"alias_name": alias_name})
            )
    except Exception:
        pass

    operations.append(
        CreateAliasOperation(
            create_alias={
                "collection_name": kbv.qdrant_collection,
                "alias_name": alias_name,
            }
        )
    )

    client.update_collection_aliases(change_aliases_operations=operations)
    print(f"[KB-Promote] Alias {alias_name} → {kbv.qdrant_collection}")

    # 更新 DB
    db.query(KnowledgeBaseVersion).filter(
        KnowledgeBaseVersion.is_production == True  # noqa: E712
    ).update({"is_production": False})
    kbv.is_production = True


def _sync_latest_to_version(db: DBSession, kbv: KnowledgeBaseVersion):
    """发布前增量同步：将 source collection 中自构建以来的新数据补进版本 collection。

    使用 upsert（幂等），已有点直接覆盖，新增点写入。
    失败不阻塞发布——宁可漏几条新数据，也不阻止版本切换。
    """
    from app.services.qdrant_sync import _get_qdrant_client, copy_to_version

    try:
        client = _get_qdrant_client()
        build_config = kbv.build_config or {}
        filters = _build_qdrant_filters(build_config)

        new_count = copy_to_version(
            version_collection=kbv.qdrant_collection,
            filters=filters if filters else None,
            cancel_event=None,
            client=client,
        )

        delta = new_count - (kbv.chunk_count or 0)
        if delta > 0:
            kbv.chunk_count = new_count
            print(f"[KB-Promote] Pre-sync: +{delta} new chunks → {kbv.qdrant_collection}")
        else:
            print(f"[KB-Promote] Pre-sync: no new data (chunk_count={kbv.chunk_count})")

    except Exception as e:
        print(f"[KB-Promote] Pre-sync warning (non-fatal): {e}")
        # 不阻塞发布——即使增量同步失败，仍可切换 alias


def promote_to_production(
    db: DBSession,
    version_id: int,
    performed_by: str = "system",
) -> KnowledgeBaseVersion:
    """将指定 KB 版本发布为线上生产版本（含发布前增量同步 + 原子 alias 切换）"""
    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")
    if kbv.status != KBVersionStatus.READY.value:
        raise ValueError("只能发布就绪状态的版本")

    # 记录当前生产版本
    current_prod = db.query(KnowledgeBaseVersion).filter(
        KnowledgeBaseVersion.is_production == True  # noqa: E712
    ).first()

    # 发布前增量同步：把构建完成后 source 里新增的数据补进版本 collection
    _sync_latest_to_version(db, kbv)

    _do_promote(db, kbv)
    db.commit()
    db.refresh(kbv)

    # 记录发布历史
    history = PromoteHistory(
        version_id=kbv.id,
        previous_version_id=current_prod.id if current_prod and current_prod.id != kbv.id else None,
        action_type=PromoteActionType.PROMOTE.value,
        performed_by=performed_by,
        notes=f"发布版本 {kbv.version_name} 到生产环境",
    )
    db.add(history)
    db.commit()
    db.refresh(kbv)

    print(f"[KB-Promote] {kbv.version_name} is now production (alias: {kbv.qdrant_collection})")
    return kbv


def rollback_to_version(
    db: DBSession,
    version_id: int,
    performed_by: str = "system",
    notes: Optional[str] = None,
) -> KnowledgeBaseVersion:
    """回滚到指定历史版本（重新发布为生产版本）"""
    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")
    if kbv.status not in (KBVersionStatus.READY.value, KBVersionStatus.ARCHIVED.value):
        raise ValueError("只能回滚到就绪或归档状态的版本")

    current_prod = db.query(KnowledgeBaseVersion).filter(
        KnowledgeBaseVersion.is_production == True  # noqa: E712
    ).first()

    # 回滚前增量同步：把 source 里新增的数据补进目标版本 collection
    _sync_latest_to_version(db, kbv)

    _do_promote(db, kbv)
    db.commit()
    db.refresh(kbv)

    # 记录回滚历史
    history = PromoteHistory(
        version_id=kbv.id,
        previous_version_id=current_prod.id if current_prod and current_prod.id != kbv.id else None,
        action_type=PromoteActionType.ROLLBACK.value,
        performed_by=performed_by,
        notes=notes or f"回滚到版本 {kbv.version_name}",
    )
    db.add(history)
    db.commit()
    db.refresh(kbv)

    print(f"[KB-Rollback] Rolled back to {kbv.version_name}")
    return kbv


# ==================== 归档 & 删除 & 清理 ====================

def archive_kb_version(db: DBSession, version_id: int) -> KnowledgeBaseVersion:
    """归档版本（删除 Qdrant collection，保留数据库记录）"""
    from app.services.qdrant_sync import _get_qdrant_client

    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")
    if kbv.status == KBVersionStatus.ARCHIVED.value:
        raise ValueError("版本已归档")
    if kbv.status == KBVersionStatus.BUILDING.value:
        raise ValueError("构建中的版本不可归档")
    if kbv.is_production:
        raise ValueError("不能归档线上生产版本，请先发布其他版本")

    # 删除 Qdrant collection
    if kbv.qdrant_collection:
        try:
            client = _get_qdrant_client()
            client.delete_collection(kbv.qdrant_collection)
            print(f"[KB-Archive] Deleted Qdrant collection: {kbv.qdrant_collection}")
        except Exception as e:
            print(f"[KB-Archive] Failed to delete Qdrant collection {kbv.qdrant_collection}: {e}")

    kbv.status = KBVersionStatus.ARCHIVED.value
    db.commit()
    db.refresh(kbv)
    return kbv


def delete_kb_version(db: DBSession, version_id: int) -> dict:
    """删除知识库版本（数据库记录 + Qdrant collection）"""
    from app.services.qdrant_sync import _get_qdrant_client
    from app.models.eval import EvalTask

    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")

    # 不能删除线上版本
    if kbv.is_production:
        raise ValueError("不能删除线上生产版本，请先发布其他版本")

    # 检查是否被评测任务引用
    task_count = db.query(EvalTask).filter(
        EvalTask.knowledge_version_id == version_id
    ).count()
    if task_count > 0:
        raise ValueError(f"该版本被 {task_count} 个评测任务引用，无法删除")

    # 删除 Qdrant collection
    qdrant_deleted = False
    if kbv.qdrant_collection:
        try:
            client = _get_qdrant_client()
            client.delete_collection(kbv.qdrant_collection)
            qdrant_deleted = True
            print(f"[KB-Delete] Deleted Qdrant collection: {kbv.qdrant_collection}")
        except Exception as e:
            print(f"[KB-Delete] Failed to delete Qdrant collection: {e}")

    # 删除 DB 记录
    db.delete(kbv)
    db.commit()

    return {"deleted": True, "qdrant_collection_deleted": qdrant_deleted}


def cleanup_kb_versions(
    db: DBSession,
    retention_days: int = 30,
    keep_last_n: int = 3,
) -> dict:
    """清理旧的 Qdrant collections 和数据库记录。

    规则：
    1. 始终保留当前生产版本
    2. 保留最近 N 个非生产版本的 Qdrant collection
    3. 删除 archived 状态且超过 retention_days 的版本
    4. 删除 failed 状态且超过 24 小时的版本
    """
    from app.services.qdrant_sync import _get_qdrant_client

    result = {"deleted_collections": 0, "deleted_records": 0, "errors": []}

    all_versions = db.query(KnowledgeBaseVersion).order_by(
        KnowledgeBaseVersion.created_at.desc()
    ).all()

    if not all_versions:
        return result

    production = [v for v in all_versions if v.is_production]
    non_production = [v for v in all_versions if not v.is_production]

    # 需要保留的 Qdrant collection 集合
    keep_collections: set = set()
    for v in production:
        if v.qdrant_collection:
            keep_collections.add(v.qdrant_collection)
    for v in non_production[:keep_last_n]:
        if v.qdrant_collection:
            keep_collections.add(v.qdrant_collection)

    # 获取 Qdrant 连接
    try:
        client = _get_qdrant_client()
        qdrant_collections = {c.name for c in client.get_collections().collections}
    except Exception as e:
        result["errors"].append(f"Qdrant 连接失败: {e}")
        return result

    cutoff_date = datetime.utcnow() - timedelta(days=retention_days)
    failed_cutoff = datetime.utcnow() - timedelta(hours=24)

    for v in all_versions:
        should_delete = False

        # archived 且超过保留天数
        if v.status == KBVersionStatus.ARCHIVED.value and v.created_at < cutoff_date:
            if v.qdrant_collection not in keep_collections:
                should_delete = True

        # failed 且超过 24 小时
        if v.status == KBVersionStatus.FAILED.value and v.created_at < failed_cutoff:
            if v.qdrant_collection not in keep_collections:
                should_delete = True

        if not should_delete:
            continue

        # 删除 Qdrant collection
        if v.qdrant_collection and v.qdrant_collection in qdrant_collections:
            try:
                client.delete_collection(v.qdrant_collection)
                result["deleted_collections"] += 1
                qdrant_collections.discard(v.qdrant_collection)
            except Exception as e:
                result["errors"].append(f"删除 collection {v.qdrant_collection}: {e}")
                continue

        # 删除 DB 记录
        try:
            db.delete(v)
            result["deleted_records"] += 1
        except Exception as e:
            result["errors"].append(f"删除记录 {v.id}: {e}")

    db.commit()
    print(f"[KB-Cleanup] Deleted {result['deleted_collections']} collections, "
          f"{result['deleted_records']} records")
    return result


# ==================== 构建管理 ====================

def cancel_build(db: DBSession, version_id: int) -> KnowledgeBaseVersion:
    """取消正在构建的版本"""
    from app.services.qdrant_sync import _get_qdrant_client

    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")
    if kbv.status != KBVersionStatus.BUILDING.value:
        raise ValueError("只能取消构建中的版本")

    # 发送取消信号
    with _cancel_lock:
        event = _cancel_events.get(version_id)
        if event is None:
            event = threading.Event()
            _cancel_events[version_id] = event
        event.set()

    # 删除部分 Qdrant collection
    try:
        client = _get_qdrant_client()
        client.delete_collection(kbv.qdrant_collection)
        print(f"[KB-Cancel] Deleted partial Qdrant collection: {kbv.qdrant_collection}")
    except Exception as e:
        print(f"[KB-Cancel] Failed to delete Qdrant collection: {e}")

    kbv.status = KBVersionStatus.FAILED.value
    kbv.error_message = "用户取消构建"
    db.commit()
    db.refresh(kbv)

    # 清理取消事件
    with _cancel_lock:
        _cancel_events.pop(version_id, None)

    return kbv


def retry_build(db: DBSession, version_id: int) -> KnowledgeBaseVersion:
    """重试失败的构建"""
    kbv = get_kb_version(db, version_id)
    if not kbv:
        raise ValueError("版本不存在")
    if kbv.status != KBVersionStatus.FAILED.value:
        raise ValueError("只能重试失败状态的版本")

    # 重置为 building 并重新构建
    kbv.status = KBVersionStatus.BUILDING.value
    kbv.error_message = None
    db.commit()
    db.refresh(kbv)

    _start_build_background(kbv.id)
    return kbv


# ==================== 构建逻辑（内部） ====================

def _start_build_background(version_id: int):
    """后台线程启动构建"""
    with _cancel_lock:
        _cancel_events[version_id] = threading.Event()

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
        kbv.error_message = None
        db.commit()
        print(f"[KB-Version] Built {kbv.version_name}: {kbv.chunk_count} chunks")

    except Exception as e:
        print(f"[KB-Version] Build failed for {version_id}: {e}")
        try:
            kbv = db.query(KnowledgeBaseVersion).filter(KnowledgeBaseVersion.id == version_id).first()
            if kbv:
                kbv.status = KBVersionStatus.FAILED.value
                kbv.error_message = str(e)[:500]
                db.commit()
        except Exception:
            pass
    finally:
        db.close()
        with _cancel_lock:
            _cancel_events.pop(version_id, None)


def _build_qdrant_filters(build_config: dict) -> dict:
    """从 build_config 构建 Qdrant payload 过滤条件"""
    filters = {}

    time_range = build_config.get("time_range")
    if time_range:
        if time_range.get("start"):
            try:
                start_dt = datetime.fromisoformat(time_range["start"])
                filters["time_start"] = int(start_dt.timestamp())
            except (ValueError, TypeError):
                pass
        if time_range.get("end"):
            try:
                end_dt = datetime.fromisoformat(time_range["end"])
                filters["time_end"] = int(end_dt.timestamp())
            except (ValueError, TypeError):
                pass

    min_quality = build_config.get("min_quality_score")
    if min_quality is not None:
        filters["min_quality_score"] = min_quality

    categories = build_config.get("categories")
    if categories:
        filters["chunk_types"] = categories

    return filters


def _do_build(db: DBSession, kbv: KnowledgeBaseVersion, build_config: dict):
    """执行实际的构建：从 Qdrant source collection → 复制到版本 collection"""
    from app.services.qdrant_sync import _get_qdrant_client, copy_to_version

    client = _get_qdrant_client()
    collection_name = kbv.qdrant_collection
    filters = _build_qdrant_filters(build_config)

    # 获取取消事件
    with _cancel_lock:
        cancel_event = _cancel_events.get(kbv.id)

    # 从 Qdrant source collection 复制到版本 collection
    try:
        upserted = copy_to_version(
            version_collection=collection_name,
            filters=filters if filters else None,
            cancel_event=cancel_event,
            client=client,
        )
    except Exception as e:
        print(f"[KB-Version] Build error: {e}")
        raise

    kbv.chunk_count = upserted


# ==================== 增量更新（保留原逻辑） ====================

def incremental_update_kb(
    db: DBSession,
    kb_version_id: int,
    doc_ids: List[int],
) -> KnowledgeBaseVersion:
    """
    增量更新: 从 Qdrant source collection 复制指定文档的 chunks 到版本 collection。
    用于文档审批通过后将新数据推送到已有 KB 版本。
    """
    from app.services.qdrant_sync import _get_qdrant_client, _ensure_collection, copy_to_version
    from qdrant_client.models import Filter, FieldCondition, MatchAny
    from app.config import get_settings

    kbv = db.query(KnowledgeBaseVersion).filter(
        KnowledgeBaseVersion.id == kb_version_id,
        KnowledgeBaseVersion.status == KBVersionStatus.READY.value,
    ).first()
    if not kbv:
        raise ValueError("只能对就绪状态的知识库版本进行增量更新")

    settings = get_settings()
    client = _get_qdrant_client()
    _ensure_collection(client, kbv.qdrant_collection, settings.embedding_dim)

    # 从 source collection 复制 document 类型的 chunks
    # 用 session_id 过滤（格式为 doc:{file_hash}），匹配相关文档
    from app.models.chat import IngestedDocument
    docs = db.query(IngestedDocument).filter(IngestedDocument.id.in_(doc_ids)).all()
    doc_hashes = [d.file_hash for d in docs]

    if not doc_hashes:
        return kbv

    # 逐个文档从 source 复制到版本 collection
    new_count = 0
    from qdrant_client.models import PointStruct

    for file_hash in doc_hashes:
        session_filter = {"session_id": f"doc:{file_hash}"}
        # 使用 copy_to_version 但追加已有 collection（不是新建）
        # 遍历 source 中匹配的点
        for points_batch in scroll_source(filters=session_filter, batch_size=100, client=client):
            # 改写 payload，标记来源
            version_points = []
            for p in points_batch:
                payload = dict(p.payload or {})
                payload["source"] = "incremental_update"
                payload["kb_version"] = kbv.version_name
                version_points.append(PointStruct(
                    id=p.id,
                    vector=p.vector,
                    payload=payload,
                ))
            if version_points:
                client.upsert(collection_name=kbv.qdrant_collection, points=version_points)
                new_count += len(version_points)

    from app.services.qdrant_sync import scroll_source

    kbv.chunk_count = (kbv.chunk_count or 0) + new_count
    kbv.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(kbv)

    print(f"[KB-Version] Incremental update: {new_count} chunks added to {kbv.qdrant_collection}")
    return kbv
