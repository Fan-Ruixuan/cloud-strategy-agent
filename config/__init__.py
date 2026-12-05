"""云策Agent 全局配置管理包

提供集中化的配置管理，涵盖 LLM API、数据库、FAISS 向量库、
文件上传限制、检索参数、分块参数、SSE 通信等全部配置项。

使用方式:
    from config import settings
    print(settings.llm.api_key)
    print(settings.faiss.dimension)
"""

from config.settings import (
    AppInfo,
    ChunkConfig,
    ContextConfig,
    DatabaseConfig,
    DataPathConfig,
    EmbeddingConfig,
    FAISSConfig,
    LLMConfig,
    LoggingConfig,
    PaginationConfig,
    RetrievalConfig,
    ServerConfig,
    Settings,
    SSEConfig,
    UploadConfig,
    settings,
)

__all__ = [
    "AppInfo",
    "ChunkConfig",
    "ContextConfig",
    "DatabaseConfig",
    "DataPathConfig",
    "EmbeddingConfig",
    "FAISSConfig",
    "LLMConfig",
    "LoggingConfig",
    "PaginationConfig",
    "RetrievalConfig",
    "ServerConfig",
    "Settings",
    "SSEConfig",
    "UploadConfig",
    "settings",
]
