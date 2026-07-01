# -*- coding: utf-8 -*-
"""
数据采集管道
统一入口：解析 → 清洗 → 切片 → 向量化 → 入库
"""
import os
import json
import asyncio
from dataclasses import dataclass
from typing import List, Optional
from datetime import datetime
from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.models.chat import KnowledgeChunk, IngestedDocument
from app.services.document_parser import DocumentParser, DocumentResult, is_supported_file, compute_file_hash
from app.services.document_cleaner import DocumentCleaner
from app.services.embedding import get_embedding_service
from app.services.qdrant_sync import upsert_to_source, delete_from_source

settings = get_settings()


@dataclass
class IngestionResult:
    """采集结果"""
    filename: str
    success: bool
    chunk_count: int = 0
    error: str = ""


class IngestionPipeline:
    """数据采集管道"""

    def __init__(self, db: DBSession):
        self.db = db
        self.parser = DocumentParser()
        self.cleaner = DocumentCleaner()
        self.embedding_service = get_embedding_service()
        self.chunk_size = settings.ingest_chunk_size
        self.chunk_overlap = settings.ingest_chunk_overlap

    def should_process(self, file_path: str) -> bool:
        """增量判断：文件 hash 是否已存在于数据库"""
        if not os.path.exists(file_path):
            return False
        file_hash = compute_file_hash(file_path)
        existing = self.db.query(IngestedDocument).filter(
            IngestedDocument.file_hash == file_hash,
            IngestedDocument.status == "done",
        ).first()
        return existing is None

    def ingest_file(self, file_path: str) -> IngestionResult:
        """单文件完整处理流程"""
        filename = os.path.basename(file_path)

        if not is_supported_file(file_path):
            return IngestionResult(filename=filename, success=False, error="不支持的文件格式")

        file_hash = compute_file_hash(file_path)

        # 检查是否已经处理过（同 hash）
        existing = self.db.query(IngestedDocument).filter(
            IngestedDocument.file_hash == file_hash
        ).first()
        if existing and existing.status == "done":
            return IngestionResult(filename=filename, success=True, chunk_count=existing.chunk_count, error="已存在（跳过）")

        # 创建或更新采集记录
        if existing:
            doc_record = existing
            doc_record.status = "processing"
            doc_record.error_message = None
            doc_record.updated_at = datetime.utcnow()
        else:
            doc_record = IngestedDocument(
                filename=filename,
                file_hash=file_hash,
                source_type="",
                status="processing",
                file_size=os.path.getsize(file_path),
            )
            self.db.add(doc_record)

        self.db.commit()
        self.db.refresh(doc_record)

        try:
            import time

            print(f"\n{'='*60}")
            print(f"[Ingest] ▶ 开始处理: {filename}")
            print(f"{'='*60}")
            t_start = time.time()

            # 1. 解析
            print(f"\n[Ingest] ① 文档解析...")
            doc_record.pipeline_stage = "parsing"
            doc_record.pipeline_progress = 20.0
            self.db.commit()
            t1 = time.time()
            result: DocumentResult = self.parser.parse(file_path)
            doc_record.source_type = result.source_type
            # 持久化原始解析结果
            doc_record.parsed_content = result.content
            doc_record.parsed_metadata = result.metadata
            doc_record.parsed_char_count = len(result.content)
            t1_cost = time.time() - t1
            print(f"[Ingest]   ✓ 解析完成 ({t1_cost:.2f}s) — {len(result.content)} 字符")

            if not result.content.strip():
                doc_record.status = "failed"
                doc_record.error_message = "文件内容为空"
                self.db.commit()
                print(f"[Ingest]   ✗ 失败: 文件内容为空")
                return IngestionResult(filename=filename, success=False, error="文件内容为空")

            # 2. 清洗
            print(f"\n[Ingest] ② 文本清洗...")
            doc_record.pipeline_stage = "cleaning"
            doc_record.pipeline_progress = 40.0
            self.db.commit()
            t2 = time.time()
            cleaned_text = self.cleaner.clean(result.content)
            # 持久化清洗结果
            doc_record.cleaned_content = cleaned_text
            doc_record.cleaned_char_count = len(cleaned_text)
            t2_cost = time.time() - t2
            removed = len(result.content) - len(cleaned_text)
            print(f"[Ingest]   ✓ 清洗完成 ({t2_cost:.2f}s) — {len(cleaned_text)} 字符 (去除 {removed} 字符)")

            if len(cleaned_text.strip()) < 50:
                doc_record.status = "failed"
                doc_record.error_message = "清洗后内容过短"
                self.db.commit()
                print(f"[Ingest]   ✗ 失败: 清洗后内容过短 ({len(cleaned_text)} < 50)")
                return IngestionResult(filename=filename, success=False, error="清洗后内容过短")

            # 3. 切片
            print(f"\n[Ingest] ③ 文本切片 (chunk_size={self.chunk_size}, overlap={self.chunk_overlap})...")
            doc_record.pipeline_stage = "splitting"
            doc_record.pipeline_progress = 60.0
            self.db.commit()
            t3 = time.time()
            chunks = self._split_into_chunks(cleaned_text)
            t3_cost = time.time() - t3
            print(f"[Ingest]   ✓ 切片完成 ({t3_cost:.2f}s) — {len(chunks)} 个 chunks")

            if chunks:
                avg_len = sum(len(c) for c in chunks) // len(chunks)
                print(f"[Ingest]   平均长度: {avg_len} 字符/chunk")

            if not chunks:
                doc_record.status = "failed"
                doc_record.error_message = "切片结果为空"
                self.db.commit()
                print(f"[Ingest]   ✗ 失败: 切片结果为空")
                return IngestionResult(filename=filename, success=False, error="切片结果为空")

            # 4. 向量化
            print(f"\n[Ingest] ④ 向量化 ({len(chunks)} 个 chunks)...")
            doc_record.pipeline_stage = "embedding"
            doc_record.pipeline_progress = 80.0
            self.db.commit()
            t4 = time.time()
            embeddings = self.embedding_service.embed_texts(chunks)
            t4_cost = time.time() - t4
            dim = len(embeddings[0]) if embeddings else 0
            print(f"[Ingest]   ✓ 向量化完成 ({t4_cost:.2f}s) — 维度: {dim}")

            # 5. 入库（元数据→DB，向量→Qdrant）
            print(f"\n[Ingest] ⑤ 写入...")
            t5 = time.time()
            # 清理旧数据
            old_chunks = self.db.query(KnowledgeChunk).filter(
                KnowledgeChunk.session_id == f"doc:{file_hash}"
            ).all()
            old_ids = [c.id for c in old_chunks]
            for c in old_chunks:
                self.db.delete(c)
            self.db.flush()

            from qdrant_client.models import PointStruct
            points_buffer = []
            for i, (chunk_text, embedding) in enumerate(zip(chunks, embeddings)):
                chunk = KnowledgeChunk(
                    topic_summary=f"[文档] {filename}",
                    content_block=chunk_text,
                    source_ids={"document_id": doc_record.id, "chunk_index": i},
                    session_id=f"doc:{file_hash}",
                    keywords=self._extract_keywords(chunk_text),
                    chunk_type="document",
                )
                self.db.add(chunk)
                self.db.flush()
                # 向量写入 Qdrant source collection
                if embedding:
                    points_buffer.append(PointStruct(
                        id=int(chunk.id),
                        vector=embedding,
                        payload={
                            "content": chunk_text,
                            "topic": f"[文档] {filename}",
                            "session_id": f"doc:{file_hash}",
                            "keywords": chunk.keywords or [],
                            "chunk_type": "document",
                            "source": "ingestion_pipeline",
                        },
                    ))

            # 写入 Qdrant
            if points_buffer:
                try:
                    upsert_to_source(points_buffer)
                except Exception as e:
                    print(f"[Ingest] Qdrant upsert failed (metadata saved): {e}")

            # 清理旧 Qdrant 点
            if old_ids:
                try:
                    delete_from_source(old_ids)
                except Exception:
                    pass

            doc_record.status = "done"
            doc_record.pipeline_stage = "done"
            doc_record.pipeline_progress = 100.0
            doc_record.chunk_count = len(chunks)
            doc_record.updated_at = datetime.utcnow()
            self.db.commit()
            t5_cost = time.time() - t5
            print(f"[Ingest]   ✓ 入库完成 ({t5_cost:.2f}s) — {len(chunks)} chunks 已写入")

            total_cost = time.time() - t_start
            print(f"\n{'='*60}")
            print(f"[Ingest] ✅ 处理完成: {filename}")
            print(f"[Ingest]    总耗时: {total_cost:.2f}s | Chunks: {len(chunks)} | 向量维度: {dim}")
            print(f"{'='*60}\n")

            return IngestionResult(filename=filename, success=True, chunk_count=len(chunks))

        except asyncio.CancelledError:
            self.db.rollback()
            doc_record.status = "failed"
            doc_record.error_message = "任务被取消 (CancelledError)"
            self.db.commit()
            print(f"\n[Ingest] ⏹ 处理被取消: {filename}")
            return IngestionResult(filename=filename, success=False, error="任务被取消")

        except Exception as e:
            self.db.rollback()
            doc_record.status = "failed"
            doc_record.error_message = str(e)[:500]
            self.db.commit()
            print(f"\n[Ingest] ❌ 处理失败: {filename}")
            print(f"[Ingest]    错误: {e}")
            return IngestionResult(filename=filename, success=False, error=str(e))

    def ingest_directory(self, dir_path: str, incremental: bool = True) -> List[IngestionResult]:
        """批量处理目录下所有支持的文件"""
        results = []
        if not os.path.isdir(dir_path):
            print(f"[Ingest] 目录不存在: {dir_path}")
            return results

        for root, _dirs, files in os.walk(dir_path):
            for fname in files:
                file_path = os.path.join(root, fname)
                if not is_supported_file(file_path):
                    continue
                if incremental and not self.should_process(file_path):
                    continue
                result = self.ingest_file(file_path)
                results.append(result)

        return results

    def rebuild_all(self) -> List[IngestionResult]:
        """全量重建：删除所有文档类 chunks，重新处理所有已记录文件"""
        # 删除所有文档 chunks
        self.db.query(KnowledgeChunk).filter(
            KnowledgeChunk.chunk_type == "document"
        ).delete()
        # 重置所有文档记录状态
        self.db.query(IngestedDocument).update({"status": "pending", "chunk_count": 0})
        self.db.commit()

        # 重新处理监控目录
        watch_dir = os.path.abspath(settings.ingest_watch_dir)
        return self.ingest_directory(watch_dir, incremental=False)

    def delete_document(self, doc_id: int) -> bool:
        """删除单个文档及其 chunks（DB + Qdrant）"""
        doc = self.db.query(IngestedDocument).filter(IngestedDocument.id == doc_id).first()
        if not doc:
            return False

        chunks = self.db.query(KnowledgeChunk).filter(
            KnowledgeChunk.session_id == f"doc:{doc.file_hash}"
        ).all()
        chunk_ids = [c.id for c in chunks]
        for c in chunks:
            self.db.delete(c)
        self.db.delete(doc)
        self.db.commit()
        if chunk_ids:
            try:
                delete_from_source(chunk_ids)
            except Exception:
                pass
        return True

    def _split_into_chunks(self, text: str) -> List[str]:
        """按固定大小 + 重叠切片"""
        if len(text) <= self.chunk_size:
            return [text]

        chunks = []
        start = 0
        while start < len(text):
            end = start + self.chunk_size

            # 尝试在句子边界切割
            if end < len(text):
                boundary = self._find_sentence_boundary(text, end)
                if boundary > start:
                    end = boundary

            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)

            start = end - self.chunk_overlap
            if start >= len(text):
                break

        return chunks

    def _find_sentence_boundary(self, text: str, pos: int) -> int:
        """在 pos 附近寻找最近的句子结束位置"""
        search_range = min(100, self.chunk_size // 4)
        best = pos

        for offset in range(search_range):
            check_pos = pos + offset
            if check_pos >= len(text):
                break
            if text[check_pos] in "。！？\n；":
                best = check_pos + 1
                break

        if best == pos:
            for offset in range(search_range):
                check_pos = pos - offset
                if check_pos <= 0:
                    break
                if text[check_pos] in "。！？\n；":
                    best = check_pos + 1
                    break

        return best

    def _extract_keywords(self, text: str, max_keywords: int = 5) -> List[str]:
        """简单关键词提取：基于业务领域词频"""
        from app.services.knowledge import KnowledgeBuilder
        keywords = []
        for word in KnowledgeBuilder.SALES_KEYWORDS:
            if word in text:
                keywords.append(word)
            if len(keywords) >= max_keywords:
                break
        return keywords
