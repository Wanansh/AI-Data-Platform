# -*- coding: utf-8 -*-
"""
Qdrant 远程同步服务
将内网数据中台的知识切片同步到公网客服项目的 Qdrant 知识库
支持全量同步和增量同步两种模式
"""
import json
import hashlib
import time
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, field

from app.config import get_settings


@dataclass
class SyncStats:
    """同步统计"""
    total_source: int = 0
    upserted: int = 0
    skipped: int = 0
    failed: int = 0
    deleted: int = 0
    elapsed_seconds: float = 0
    errors: List[str] = field(default_factory=list)


def _get_qdrant_client():
    """获取远程 Qdrant 客户端"""
    from qdrant_client import QdrantClient

    settings = get_settings()
    if not settings.qdrant_url:
        raise RuntimeError(
            "Qdrant 未配置。请在 .env 中设置 QDRANT_URL（如 http://your-server:6333）"
        )

    kwargs = {"url": settings.qdrant_url, "timeout": 60}
    if settings.qdrant_api_key:
        kwargs["api_key"] = settings.qdrant_api_key

    return QdrantClient(**kwargs)


def check_qdrant_configured() -> bool:
    settings = get_settings()
    return bool(settings.qdrant_url)


def check_qdrant_connection() -> Dict:
    """测试 Qdrant 连接，返回集合信息"""
    settings = get_settings()
    if not settings.qdrant_url:
        return {"connected": False, "error": "QDRANT_URL 未配置"}

    try:
        client = _get_qdrant_client()
        collections = client.get_collections().collections
        collection_names = [c.name for c in collections]

        target = settings.qdrant_collection
        collection_info = None
        if target in collection_names:
            info = client.get_collection(target)
            collection_info = {
                "name": target,
                "points_count": info.points_count,
                "vectors_count": info.vectors_count,
                "status": info.status.value if info.status else "unknown",
            }

        return {
            "connected": True,
            "url": settings.qdrant_url,
            "collections": collection_names,
            "target_collection": collection_info,
        }
    except Exception as e:
        return {"connected": False, "error": str(e)}


def _ensure_collection(client, collection_name: str, vector_size: int):
    """确保集合存在，不存在则创建"""
    from qdrant_client.models import VectorParams, Distance

    collections = client.get_collections().collections
    exists = any(c.name == collection_name for c in collections)

    if not exists:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(
                size=vector_size,
                distance=Distance.COSINE,
            ),
        )
        print(f"[Qdrant] Created collection: {collection_name} (dim={vector_size})")


def _content_hash(text: str) -> str:
    """生成内容指纹，用于增量同步去重"""
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def sync_knowledge_chunks(
    db_session,
    full_sync: bool = True,
    on_progress=None,
) -> SyncStats:
    """
    将 knowledge_chunks 表的数据同步到远程 Qdrant

    Args:
        db_session: SQLAlchemy session
        full_sync: True=全量（先清空再写入），False=增量（只 upsert 新数据）
        on_progress: 回调函数 (completed, total)

    Returns:
        SyncStats 同步统计
    """
    from qdrant_client.models import PointStruct
    from app.models.chat import KnowledgeChunk, HAS_PGVECTOR

    settings = get_settings()
    stats = SyncStats()
    start_time = time.time()

    client = _get_qdrant_client()
    collection = settings.qdrant_collection
    vector_size = settings.embedding_dim

    _ensure_collection(client, collection, vector_size)

    # 全量同步：先清空集合
    if full_sync:
        try:
            client.delete_collection(collection)
            _ensure_collection(client, collection, vector_size)
            print(f"[Qdrant] Full sync: cleared collection {collection}")
        except Exception as e:
            stats.errors.append(f"清空集合失败: {e}")

    # 查询所有有 embedding 的知识块
    chunks = db_session.query(KnowledgeChunk).filter(
        KnowledgeChunk.embedding.isnot(None)
    ).all()

    stats.total_source = len(chunks)
    if not chunks:
        stats.elapsed_seconds = time.time() - start_time
        return stats

    # 增量模式：获取远程已有的 ID 集合
    existing_ids = set()
    if not full_sync:
        try:
            scroll_result = client.scroll(
                collection_name=collection,
                limit=10000,
                with_payload=False,
                with_vectors=False,
            )
            existing_ids = {str(p.id) for p in scroll_result[0]}
        except Exception:
            pass

    # 批量 upsert
    batch_size = 100
    points_buffer = []

    for i, chunk in enumerate(chunks):
        try:
            # 解析 embedding
            raw = chunk.embedding
            if isinstance(raw, str):
                if not raw.strip():
                    stats.skipped += 1
                    continue
                vector = json.loads(raw)
            elif isinstance(raw, list):
                vector = raw
            else:
                vector = list(raw)

            if not vector or len(vector) != vector_size:
                stats.skipped += 1
                continue

            point_id = str(chunk.id)

            # 增量模式跳过已存在的
            if not full_sync and point_id in existing_ids:
                stats.skipped += 1
                if on_progress:
                    on_progress(i + 1, stats.total_source)
                continue

            # 解析 JSON 字段
            keywords = chunk.keywords
            if isinstance(keywords, str):
                try:
                    keywords = json.loads(keywords)
                except Exception:
                    keywords = []
            if not isinstance(keywords, list):
                keywords = []

            # 构造 payload
            payload = {
                "content": chunk.content_block or "",
                "topic": chunk.topic_summary or "",
                "session_id": chunk.session_id or "",
                "keywords": keywords,
                "chunk_type": chunk.chunk_type or "chat",
                "start_time": chunk.start_time,
                "end_time": chunk.end_time,
                "source": "data_platform",
            }

            points_buffer.append(PointStruct(
                id=int(chunk.id),
                vector=vector,
                payload=payload,
            ))

        except Exception as e:
            stats.failed += 1
            if len(stats.errors) < 10:
                stats.errors.append(f"chunk {chunk.id}: {e}")

        # 批量写入
        if len(points_buffer) >= batch_size:
            try:
                client.upsert(collection_name=collection, points=points_buffer)
                stats.upserted += len(points_buffer)
            except Exception as e:
                stats.failed += len(points_buffer)
                if len(stats.errors) < 10:
                    stats.errors.append(f"batch upsert: {e}")
            points_buffer = []

        if on_progress:
            on_progress(i + 1, stats.total_source)

    # 写入剩余
    if points_buffer:
        try:
            client.upsert(collection_name=collection, points=points_buffer)
            stats.upserted += len(points_buffer)
        except Exception as e:
            stats.failed += len(points_buffer)
            if len(stats.errors) < 10:
                stats.errors.append(f"final batch: {e}")

    stats.elapsed_seconds = round(time.time() - start_time, 2)
    print(
        f"[Qdrant] Sync done: {stats.upserted} upserted, "
        f"{stats.skipped} skipped, {stats.failed} failed "
        f"({stats.elapsed_seconds}s)"
    )
    return stats


def sync_rag_data(
    db_session,
    full_sync: bool = True,
    categories: Optional[List[str]] = None,
    include_custom: bool = True,
    on_progress=None,
) -> SyncStats:
    """
    将已标注的 RAG 问答数据同步到远程 Qdrant
    数据来源：approved 的 StagingConversation + 激活的 CustomConversation
    会重新生成 embedding（基于 question + answer 拼接）

    Args:
        db_session: SQLAlchemy session
        full_sync: True=全量，False=增量
        categories: 类别过滤
        include_custom: 是否包含自定义数据
        on_progress: 进度回调
    """
    from qdrant_client.models import PointStruct
    from app.models.chat import StagingConversation, CustomConversation
    from app.services.embedding import get_embedding_service

    settings = get_settings()
    stats = SyncStats()
    start_time = time.time()

    client = _get_qdrant_client()
    collection = settings.qdrant_collection
    vector_size = settings.embedding_dim
    embedding_svc = get_embedding_service()

    _ensure_collection(client, collection, vector_size)

    if full_sync:
        try:
            client.delete_collection(collection)
            _ensure_collection(client, collection, vector_size)
        except Exception as e:
            stats.errors.append(f"清空集合失败: {e}")

    # 收集待同步的 Q&A 数据
    qa_items = []

    # 1) 已审核通过的标注数据
    query = db_session.query(StagingConversation).filter(
        StagingConversation.status == "approved"
    )
    if categories:
        query = query.filter(
            (StagingConversation.auto_category.in_(categories))
            | (StagingConversation.human_category.in_(categories))
        )
    for item in query.all():
        question = item.human_question or item.auto_question or ""
        answer = item.human_answer or item.auto_answer or ""
        if not question.strip() or not answer.strip():
            # 如果没有 Q&A，尝试用 cleaned_text
            content = item.cleaned_text or item.original_text or ""
            if len(content.strip()) < 20:
                continue
            question = item.auto_question or "对话内容"
            answer = content
        cat = item.human_category or item.auto_category or "sales"
        qa_items.append({
            "id": f"staging_{item.id}",
            "question": question.strip(),
            "answer": answer.strip(),
            "category": cat,
            "session_id": item.session_id or "",
            "source": "labeled",
        })

    # 2) 自定义数据
    if include_custom:
        cq = db_session.query(CustomConversation).filter(
            CustomConversation.is_active == True  # noqa: E712
        )
        if categories:
            cq = cq.filter(CustomConversation.category.in_(categories))
        for item in cq.all():
            if not item.conversation_json:
                continue
            conv = item.conversation_json
            if isinstance(conv, str):
                try:
                    conv = json.loads(conv)
                except Exception:
                    continue
            user_msgs = [t["content"] for t in conv if t.get("role") == "user"]
            asst_msgs = [t["content"] for t in conv if t.get("role") == "assistant"]
            if not user_msgs or not asst_msgs:
                continue
            qa_items.append({
                "id": f"custom_{item.id}",
                "question": user_msgs[0],
                "answer": "\n".join(asst_msgs),
                "category": item.category or "sales",
                "session_id": "",
                "source": "custom",
            })

    stats.total_source = len(qa_items)
    if not qa_items:
        stats.elapsed_seconds = time.time() - start_time
        return stats

    # 批量生成 embedding（用 question 作为检索向量）
    batch_size = 32
    points_buffer = []

    for batch_start in range(0, len(qa_items), batch_size):
        batch = qa_items[batch_start: batch_start + batch_size]
        texts = [item["question"] for item in batch]

        try:
            embeddings = embedding_svc.embed_texts(texts)
        except Exception as e:
            stats.failed += len(batch)
            if len(stats.errors) < 10:
                stats.errors.append(f"embedding batch {batch_start}: {e}")
            continue

        for j, item in enumerate(batch):
            vector = embeddings[j]
            if not vector or len(vector) != vector_size:
                stats.skipped += 1
                continue

            # 用稳定的数值 ID
            stable_id = int(hashlib.md5(item["id"].encode()).hexdigest()[:15], 16)

            points_buffer.append(PointStruct(
                id=stable_id,
                vector=vector,
                payload={
                    "question": item["question"],
                    "answer": item["answer"],
                    "category": item["category"],
                    "session_id": item["session_id"],
                    "source": item["source"],
                    "source_id": item["id"],
                    "synced_from": "data_platform",
                },
            ))

        # 批量写入
        if len(points_buffer) >= 100:
            try:
                client.upsert(collection_name=collection, points=points_buffer)
                stats.upserted += len(points_buffer)
            except Exception as e:
                stats.failed += len(points_buffer)
                if len(stats.errors) < 10:
                    stats.errors.append(f"upsert: {e}")
            points_buffer = []

        if on_progress:
            on_progress(min(batch_start + batch_size, len(qa_items)), len(qa_items))

    # 写入剩余
    if points_buffer:
        try:
            client.upsert(collection_name=collection, points=points_buffer)
            stats.upserted += len(points_buffer)
        except Exception as e:
            stats.failed += len(points_buffer)
            if len(stats.errors) < 10:
                stats.errors.append(f"final: {e}")

    stats.elapsed_seconds = round(time.time() - start_time, 2)
    print(
        f"[Qdrant/RAG] Sync done: {stats.upserted} upserted, "
        f"{stats.skipped} skipped, {stats.failed} failed "
        f"({stats.elapsed_seconds}s)"
    )
    return stats


# ==================== Source Collection 管理（统一向量入口） ====================

SOURCE_COLLECTION_SUFFIX = "_source"


def get_source_collection_name() -> str:
    """获取 source collection 名称"""
    settings = get_settings()
    return settings.qdrant_collection + SOURCE_COLLECTION_SUFFIX


def ensure_source_collection(client=None) -> str:
    """确保 source collection 存在，返回其名称"""
    if client is None:
        client = _get_qdrant_client()
    settings = get_settings()
    source_name = get_source_collection_name()
    _ensure_collection(client, source_name, settings.embedding_dim)
    return source_name


def upsert_to_source(points: list, client=None) -> int:
    """批量 upsert 到 source collection，返回写入数量"""
    if client is None:
        client = _get_qdrant_client()
    source_name = ensure_source_collection(client)
    if not points:
        return 0
    batch_size = 100
    upserted = 0
    for i in range(0, len(points), batch_size):
        batch = points[i:i + batch_size]
        client.upsert(collection_name=source_name, points=batch)
        upserted += len(batch)
    return upserted


def delete_from_source(point_ids: list, client=None) -> bool:
    """从 source collection 按 ID 删除点"""
    if client is None:
        client = _get_qdrant_client()
    source_name = get_source_collection_name()
    try:
        client.delete(collection_name=source_name, points_selector=point_ids)
        return True
    except Exception:
        return False


def search_source(
    query_vector: list,
    limit: int = 10,
    filters: Optional[dict] = None,
    client=None,
) -> list[dict]:
    """在 source collection 中执行向量检索，返回带 similarity 的结果列表"""
    from qdrant_client.models import Filter, FieldCondition, MatchValue, Range
    if client is None:
        client = _get_qdrant_client()
    source_name = get_source_collection_name()

    qdrant_filter = None
    if filters:
        conditions = []
        if "chunk_type" in filters:
            conditions.append(FieldCondition(
                key="chunk_type", match=MatchValue(value=filters["chunk_type"])
            ))
        if "session_id" in filters:
            conditions.append(FieldCondition(
                key="session_id", match=MatchValue(value=filters["session_id"])
            ))
        if "min_quality_score" in filters:
            conditions.append(FieldCondition(
                key="quality_score", range=Range(gte=filters["min_quality_score"])
            ))
        if conditions:
            qdrant_filter = Filter(must=conditions)

    results = client.search(
        collection_name=source_name,
        query_vector=query_vector,
        limit=limit * 3,  # 多取一些，用于加权后重排
        with_payload=True,
        query_filter=qdrant_filter,
    )

    items = []
    for r in results:
        payload = r.payload or {}
        sim = float(r.score)
        # labeled 类型加权 1.2x
        if payload.get("chunk_type") == "labeled":
            sim *= 1.2
        items.append({
            "id": r.id,
            "content_block": payload.get("content", ""),
            "topic_summary": payload.get("topic", ""),
            "session_id": payload.get("session_id", ""),
            "keywords": payload.get("keywords", []),
            "chunk_type": payload.get("chunk_type", "chat"),
            "start_time": payload.get("start_time"),
            "end_time": payload.get("end_time"),
            "quality_score": payload.get("quality_score"),
            "similarity": sim,
            "source": payload.get("chunk_type", "chat"),
        })

    items.sort(key=lambda x: x["similarity"], reverse=True)
    return items[:limit]


def scroll_source(
    filters: Optional[dict] = None,
    batch_size: int = 100,
    client=None,
):
    """分页 scroll source collection 所有点，支持 payload 过滤。
    返回生成器，每次 yield (points_batch, next_offset)。
    用于 KB 版本构建时批量复制数据。
    """
    from qdrant_client.models import Filter, FieldCondition, MatchValue, Range
    if client is None:
        client = _get_qdrant_client()
    source_name = get_source_collection_name()

    qdrant_filter = None
    if filters:
        conditions = []
        if "chunk_types" in filters and filters["chunk_types"]:
            from qdrant_client.models import MatchAny
            conditions.append(FieldCondition(
                key="chunk_type", match=MatchAny(any=filters["chunk_types"])
            ))
        if "min_quality_score" in filters:
            conditions.append(FieldCondition(
                key="quality_score", range=Range(gte=filters["min_quality_score"])
            ))
        if "time_start" in filters:
            conditions.append(FieldCondition(
                key="start_time", range=Range(gte=filters["time_start"])
            ))
        if "time_end" in filters:
            conditions.append(FieldCondition(
                key="end_time", range=Range(lte=filters["time_end"])
            ))
        if conditions:
            qdrant_filter = Filter(must=conditions)

    offset = None
    while True:
        result = client.scroll(
            collection_name=source_name,
            limit=batch_size,
            offset=offset,
            with_payload=True,
            with_vectors=True,
            scroll_filter=qdrant_filter,
        )
        points, next_offset = result
        if not points:
            break
        yield points
        if next_offset is None:
            break
        offset = next_offset


def search_production(
    query_vector: list,
    limit: int = 10,
    filters: Optional[dict] = None,
    client=None,
) -> list[dict]:
    """通过 alias 在生产 collection 中执行向量检索。

    alias 由 KB 版本管理的 promote/rollback 控制指向哪个版本 collection，
    生产查询始终走 alias，版本切换对查询透明。
    """
    from qdrant_client.models import Filter, FieldCondition, MatchValue, Range
    if client is None:
        client = _get_qdrant_client()
    settings = get_settings()
    alias_name = settings.qdrant_collection

    qdrant_filter = None
    if filters:
        conditions = []
        if "chunk_type" in filters:
            conditions.append(FieldCondition(
                key="chunk_type", match=MatchValue(value=filters["chunk_type"])
            ))
        if "session_id" in filters:
            conditions.append(FieldCondition(
                key="session_id", match=MatchValue(value=filters["session_id"])
            ))
        if "min_quality_score" in filters:
            conditions.append(FieldCondition(
                key="quality_score", range=Range(gte=filters["min_quality_score"])
            ))
        if conditions:
            qdrant_filter = Filter(must=conditions)

    results = client.search(
        collection_name=alias_name,
        query_vector=query_vector,
        limit=limit * 3,  # 多取一些，用于加权后重排
        with_payload=True,
        query_filter=qdrant_filter,
    )

    items = []
    for r in results:
        payload = r.payload or {}
        sim = float(r.score)
        # labeled 类型加权 1.2x
        if payload.get("chunk_type") == "labeled":
            sim *= 1.2
        items.append({
            "id": r.id,
            "content_block": payload.get("content", ""),
            "topic_summary": payload.get("topic", ""),
            "session_id": payload.get("session_id", ""),
            "keywords": payload.get("keywords", []),
            "chunk_type": payload.get("chunk_type", "chat"),
            "start_time": payload.get("start_time"),
            "end_time": payload.get("end_time"),
            "quality_score": payload.get("quality_score"),
            "similarity": sim,
            "source": payload.get("chunk_type", "chat"),
        })

    items.sort(key=lambda x: x["similarity"], reverse=True)
    return items[:limit]


def copy_to_version(
    version_collection: str,
    filters: Optional[dict] = None,
    cancel_event=None,
    client=None,
) -> int:
    """从 source collection 复制数据到版本 collection，支持过滤和取消。
    返回复制的点数量。
    """
    from qdrant_client.models import PointStruct
    if client is None:
        client = _get_qdrant_client()
    settings = get_settings()
    _ensure_collection(client, version_collection, settings.embedding_dim)

    total = 0
    batch_buffer = []
    batch_upsert_size = 100

    for points_batch in scroll_source(filters=filters, batch_size=100, client=client):
        if cancel_event and cancel_event.is_set():
            try:
                client.delete_collection(version_collection)
            except Exception:
                pass
            raise Exception("构建已被用户取消")

        for point in points_batch:
            payload = dict(point.payload or {})
            payload["source"] = "kb_version"

            batch_buffer.append(PointStruct(
                id=point.id,
                vector=point.vector,
                payload=payload,
            ))

        if len(batch_buffer) >= batch_upsert_size:
            client.upsert(collection_name=version_collection, points=batch_buffer)
            total += len(batch_buffer)
            batch_buffer = []

    if batch_buffer:
        client.upsert(collection_name=version_collection, points=batch_buffer)
        total += len(batch_buffer)

    return total
