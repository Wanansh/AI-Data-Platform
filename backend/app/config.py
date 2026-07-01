# -*- coding: utf-8 -*-
"""
应用配置
"""
from pydantic_settings import BaseSettings
from functools import lru_cache
import os


class Settings(BaseSettings):
    """应用设置"""
    
    # 数据库配置（默认与 Docker / 线上保持一致）
    database_url: str = "postgresql://postgres:aidatahub2024@localhost:5432/aidatahub"
    
    # OpenAI 配置
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    
    # DeepSeek 配置
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    
    # Embedding 配置
    embedding_mode: str = "local"  # local / cloud
    embedding_model: str = "BAAI/bge-m3"  # 本地模型名
    embedding_dim: int = 1024  # 模型输出维度（BGE-M3 = 1024）
    # 云端 Embedding API（DashScope / Ark，OpenAI 兼容接口）— embedding_mode=cloud 时使用
    ark_api_key: str = ""
    ark_embedding_model: str = "text-embedding-v3"
    ark_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    
    # 微信数据库路径（默认与 docker-compose 挂载源保持一致）
    wechat_db_path: str = "../Msg/Msg"
    
    # 微信语音文件路径
    voice_file_path: str = "../FileStorage/Voice"
    
    # 火山引擎 OSS (TOS) 配置
    tos_access_key: str = ""
    tos_secret_key: str = ""
    tos_endpoint: str = ""        # e.g. https://tos-cn-beijing.volces.com
    tos_region: str = "cn-beijing"
    tos_bucket: str = ""
    tos_path_prefix: str = ""   # TOS 路径前缀，区分环境（如 dev/ prod/）
    
    # 远程 Qdrant 配置（公网客服知识库）
    qdrant_url: str = ""              # e.g. http://your-server:6333
    qdrant_api_key: str = ""          # Qdrant Cloud / 自部署的 API Key（可选）
    qdrant_collection: str = "sales_knowledge"  # 集合名称
    
    # 知识库构建配置
    chunk_time_window_seconds: int = 300             # 切片时间窗口（秒）
    chunk_min_messages: int = 3                      # 最少消息数
    chunk_max_messages: int = 30                     # 最多消息数
    chunk_min_content_length: int = 80               # chunk 最低字数门槛
    chunk_min_quality_score: float = 0.4             # chunk 最低质量分（0~1）
    
    # JWT 认证配置
    jwt_secret_key: str = "aidatahub-dev-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    
    # 数据采集配置
    ingest_watch_dir: str = "../data/ingest"        # 文件夹监控目录
    ingest_upload_dir: str = "../data/uploads"      # API 上传文件存储目录
    ingest_scan_interval_minutes: int = 60          # 定时扫描间隔（分钟）
    ingest_chunk_size: int = 512                    # 文档切片大小（字符数）
    ingest_chunk_overlap: int = 64                  # 切片重叠字符数
    ingest_enable_watcher: bool = True              # 是否启用文件夹监控
    ingest_enable_scheduler: bool = True            # 是否启用定时任务

    # 服务配置
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    debug: bool = True
    app_env: str = "dev"       # dev / prod，区分本地和线上环境
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    """获取配置单例"""
    return Settings()
