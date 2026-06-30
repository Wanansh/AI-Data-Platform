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
