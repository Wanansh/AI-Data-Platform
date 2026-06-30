# -*- coding: utf-8 -*-
"""
Embedding 服务
支持两种模式：
- local: 使用 sentence-transformers 本地模型（默认）
- cloud: 使用 DashScope/Ark 兼容 API
"""
import os
import requests as http_requests
from typing import List, Optional

from app.config import get_settings

settings = get_settings()

# BGE-M3 从 ModelScope 下载的本地路径（国内可用，无需 HuggingFace）
_MODELSCOPE_BGE_M3 = os.path.join(
    os.path.expanduser("~"), ".cache", "modelscope", "BAAI", "bge-m3"
)

# 模型名 → 本地路径映射（优先用 ModelScope 缓存，避免 HuggingFace 下载超时）
_MODEL_PATH_MAP: dict[str, str] = {
    "BAAI/bge-m3": _MODELSCOPE_BGE_M3,
}


class EmbeddingService:
    """Embedding 服务"""

    def __init__(self):
        self._local_model = None

    def _get_local_model(self):
        """延迟加载本地模型（优先使用 ModelScope 缓存）"""
        if self._local_model is None:
            from sentence_transformers import SentenceTransformer
            model_name = settings.embedding_model

            # 优先使用 ModelScope 本地缓存，避免 HuggingFace 下载超时
            local_path = _MODEL_PATH_MAP.get(model_name)
            if local_path and os.path.isdir(local_path):
                print(f"[INFO] Loading local embedding model from ModelScope cache: {local_path}")
                self._local_model = SentenceTransformer(local_path)
            else:
                print(f"[INFO] Loading local embedding model: {model_name}")
                self._local_model = SentenceTransformer(model_name)

            dim = self._local_model.get_sentence_embedding_dimension()
            print(f"[INFO] Model loaded (dim={dim})")
        return self._local_model

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """批量生成文本向量"""
        if not texts:
            return []

        if settings.embedding_mode == "cloud":
            return self._embed_cloud(texts)
        else:
            return self._embed_local(texts)

    def embed_text(self, text: str) -> List[float]:
        """生成单个文本向量"""
        results = self.embed_texts([text])
        return results[0] if results else []

    def _embed_local(self, texts: List[str]) -> List[List[float]]:
        """本地 sentence-transformers 推理"""
        model = self._get_local_model()
        embeddings = model.encode(texts, show_progress_bar=False, normalize_embeddings=True)
        return embeddings.tolist()

    def _embed_cloud(self, texts: List[str]) -> List[List[float]]:
        """云端 API 调用"""
        if not settings.ark_api_key or not settings.ark_embedding_model:
            raise RuntimeError(
                "未配置云端 Embedding API，请设置 ARK_API_KEY 和 ARK_EMBEDDING_MODEL，"
                "或将 EMBEDDING_MODE 改为 local"
            )

        base_url = settings.ark_base_url.rstrip('/')
        url = f"{base_url}/embeddings"
        headers = {
            "Authorization": f"Bearer {settings.ark_api_key}",
            "Content-Type": "application/json",
        }

        all_embeddings = []
        batch_size = 16
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            payload = {
                "model": settings.ark_embedding_model,
                "input": batch,
            }

            response = http_requests.post(url, json=payload, headers=headers, timeout=30)

            if response.status_code != 200:
                error_detail = response.text[:500]
                print(f"[ERROR] Cloud Embedding failed (HTTP {response.status_code}): {error_detail}")
                raise RuntimeError(f"Cloud Embedding API error: {response.status_code} - {error_detail}")

            data = response.json()
            batch_embeddings = [item["embedding"] for item in data["data"]]
            all_embeddings.extend(batch_embeddings)

            if i == 0:
                dim = len(batch_embeddings[0])
                print(f"[INFO] Using Cloud Embedding (model={settings.ark_embedding_model}, dim={dim})")

        return all_embeddings


_embedding_service: Optional[EmbeddingService] = None


def get_embedding_service() -> EmbeddingService:
    """获取 Embedding 服务单例"""
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service
