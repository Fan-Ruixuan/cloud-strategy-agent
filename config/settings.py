"""
云策Agent 全局配置管理模块

集中管理 LLM API、SQLite 数据库、FAISS 向量库、向量嵌入模型、
双层分块参数、混合检索权重、文件上传限制、SSE 流式通信、分页、
上下文 Token 限制、数据存储路径等全部配置项。

设计原则:
    1. 所有配置项支持通过 .env 环境变量覆盖默认值，禁止硬编码；
    2. 底层 RAG 硬性参数（分块大小、检索权重、向量维度）标注为禁止修改；
    3. 运营业务参数（文件限制、分页条数、SSE 超时）可按部署环境调整。

环境变量加载:
    模块导入时自动尝试加载项目根目录 .env 文件（依赖 python-dotenv），
    若未安装则降级为仅读取系统环境变量，不影响核心功能。
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

# 尝试加载 .env 文件；未安装 python-dotenv 时降级为系统环境变量
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

# ───────────────────────── 项目根目录 ─────────────────────────

BASE_DIR = Path(__file__).resolve().parent.parent


# ───────────────────────── 应用信息 ─────────────────────────


@dataclass
class AppInfo:
    """应用基本信息，用于日志标识和健康检测响应"""

    name: str = "云策Agent"
    version: str = "1.0.0"


# ───────────────────────── LLM 大模型配置 ─────────────────────────


@dataclass
class LLMConfig:
    """LLM 大模型 API 配置（兼容 OpenAI 标准接口，支持百度千帆等）

    历史避坑:
        - base_url 末尾必须携带斜杠 /，否则国产兼容网关路由拼接出错；
        - 模型名称严格匹配平台规范，不可简写；
        - 使用独立 httpx.Client 注入客户端，不传递 proxies 参数；
        - 千帆网页体验权限与 API 调用权限是两套独立体系，需单独开通。
    """

    # API 密钥（千帆/OpenAI 兼容接口），需单独开通 API 调用权限
    api_key: str = os.getenv("LLM_API_KEY", "")
    # base_url 末尾必须携带斜杠（千帆兼容接口要求）
    base_url: str = os.getenv("LLM_BASE_URL", "https://qianfan.baidubce.com/v2/")
    # 模型名称严格匹配平台规范（如 ernie-4.0-8k-latest）
    model_name: str = os.getenv("LLM_MODEL_NAME", "ernie-4.0-8k-latest")
    # 请求超时时间（秒）
    timeout: int = int(os.getenv("LLM_TIMEOUT", "60"))
    # 单次最大生成 token 数
    max_tokens: int = int(os.getenv("LLM_MAX_TOKENS", "2048"))
    # 生成温度参数（0~1，值越低输出越稳定）
    temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.3"))
    # Prompt 模板名称（强约束问答模板，禁止 LLM 编造内容）
    prompt_template: str = os.getenv("LLM_PROMPT_TEMPLATE", "strict_rag")


# ───────────────────────── SQLite 数据库配置 ─────────────────────────


@dataclass
class DatabaseConfig:
    """SQLite 数据库配置

    使用 SQLite 轻量持久化存储五大核心数据表：
    活动(Activity)、文件(File)、内容片段(TextChunk)、图片素材(ImageAsset)、引用(Citation)
    """

    # 数据库文件路径
    path: str = os.getenv("DB_PATH", str(BASE_DIR / "data" / "cloud_strategy.db"))


# ───────────────────────── FAISS 向量库配置 ─────────────────────────


@dataclass
class FAISSConfig:
    """FAISS 向量库配置

    使用 FAISS-CPU 本地持久化存储，无服务部署、零运维。
    向量维度固定 768 维（BGE-base-zh 输出维度），禁止修改。
    """

    # 索引文件保存路径（不含扩展名，FAISS 自动追加 .index）
    index_path: str = os.getenv("FAISS_INDEX_PATH", str(BASE_DIR / "data" / "faiss_index"))
    # 向量维度（BGE-base-zh 固定 768 维，禁止修改）
    dimension: int = 768
    # 文件互斥锁超时时间（秒），防止多线程读写损坏索引
    lock_timeout: int = int(os.getenv("FAISS_LOCK_TIMEOUT", "30"))
    # 索引自动保存间隔（新增 N 个文档后自动持久化）
    save_interval: int = int(os.getenv("FAISS_SAVE_INTERVAL", "100"))


# ───────────────────────── 向量嵌入模型配置 ─────────────────────────


@dataclass
class EmbeddingConfig:
    """向量嵌入模型配置

    全局统一 BGE-base-zh 768 维向量输出，避免维度不匹配入库报错。
    """

    # BGE-base-zh 模型标识（HuggingFace 格式）
    model_name: str = os.getenv("EMBEDDING_MODEL_NAME", "BAAI/bge-base-zh")
    # 向量维度（禁止修改，与 FAISSConfig.dimension 保持一致）
    dimension: int = 768
    # 批量编码大小（根据内存调整，低配设备建议 16~32）
    batch_size: int = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))
    # 模型缓存目录（None 时使用 HuggingFace 默认路径）
    cache_dir: str = os.getenv("EMBEDDING_CACHE_DIR", "")
    # 推理设备（cpu/cuda），全程无需 GPU，默认 cpu
    device: str = os.getenv("EMBEDDING_DEVICE", "cpu")
    # 向量归一化开关（BGE 模型建议开启，开启后向量 L2 归一化）
    normalize: bool = os.getenv("EMBEDDING_NORMALIZE", "true").lower() == "true"


# ───────────────────────── 双层分块参数 ─────────────────────────


@dataclass
class ChunkConfig:
    """双层父子分块参数（硬性参数，禁止修改）

    自研递归分割器，脱离 LangChain 版本依赖。
    - 子块：256 token，重叠 32 token，负责细节精准检索；
    - 父块：768 token，重叠 64 token，负责补齐上下文；
    - 分片带元数据绑定父子 ID，检索后自动向上扩展父块内容。
    """

    # 子块大小（token），禁止修改
    child_chunk_size: int = 256
    # 子块重叠（token），禁止修改
    child_chunk_overlap: int = 32
    # 父块大小（token），禁止修改
    parent_chunk_size: int = 768
    # 父块重叠（token），禁止修改
    parent_chunk_overlap: int = 64


# ───────────────────────── 混合检索配置 ─────────────────────────


@dataclass
class RetrievalConfig:
    """混合检索配置

    BM25(排名权重 0.4) + 向量语义(排名权重 0.6) RRF 融合检索。
    字符级中文分词构建 BM25 索引，RRF 只依赖两路排名，
    按融合得分排序返回 topK 结果，检索后自动关联父块补充完整上下文。

    权重参数为硬性约定，禁止修改。
    """

    # BM25 关键词检索权重（禁止修改）
    bm25_weight: float = 0.4
    # 向量语义检索权重（禁止修改）
    vector_weight: float = 0.6
    # 检索返回 top_k 数量
    top_k: int = int(os.getenv("RETRIEVAL_TOP_K", "10"))
    # OCR 低置信度过滤阈值（低于此值的识别结果不作为确定事实）
    ocr_confidence_threshold: float = 0.6
    # BM25 索引持久化路径（不含扩展名，自动追加 .bm25）
    bm25_index_path: str = os.getenv("BM25_INDEX_PATH", str(BASE_DIR / "data" / "bm25_index"))
    # 候选扩充倍数（每路召回 top_k × N 条候选，融合后再取 top_k）
    candidate_multiplier: int = int(os.getenv("RETRIEVAL_CANDIDATE_MULTIPLIER", "2"))


# ───────────────────────── 文件上传限制配置 ─────────────────────────


@dataclass
class UploadConfig:
    """文件上传限制配置

    适配轻量部署环境，限制单次上传数量和文件大小，避免大批量实时解析。
    """

    # 单文件最大大小（MB）
    max_file_size_mb: int = 20
    # 单次批量上传最大文件数
    max_batch_files: int = 8
    # 图片分辨率上限（像素，长边）
    max_image_resolution: int = 4096
    # 支持的文本文件类型
    supported_text_extensions: tuple = (".txt", ".md", ".pdf", ".docx")
    # 支持的图片文件类型
    supported_image_extensions: tuple = (".png", ".jpg", ".jpeg")


# ───────────────────────── SSE 流式通信配置 ─────────────────────────


@dataclass
class SSEConfig:
    """SSE 流式通信配置

    前端 useSSE Hook 依据此配置实现：
    - 30s 无数据自动断开；
    - 失败 3 次内自动重连。
    """

    # 无数据自动断开时间（秒）
    timeout_seconds: int = 30
    # 失败最大重连次数
    max_reconnect_attempts: int = 3


# ───────────────────────── 分页配置 ─────────────────────────


@dataclass
class PaginationConfig:
    """分页配置

    素材列表、会话列表统一每页 15 条，接口携带 page/pageSize 参数。
    """

    # 每页条数
    page_size: int = 15


# ───────────────────────── 会话上下文配置 ─────────────────────────


@dataclass
class ContextConfig:
    """会话上下文配置

    全局限制单会话最大上下文 token：4000，超长自动截断历史消息。
    """

    # 单会话最大上下文 token 数
    max_context_tokens: int = 4000


# ───────────────────────── 数据存储路径配置 ─────────────────────────


@dataclass
class DataPathConfig:
    """数据存储路径配置

    运营图文素材统一存储目录，包含用户上传、解析产物和预置演示数据。
    """

    # 运营图文素材存储根目录
    data_dir: str = os.getenv("DATA_DIR", str(BASE_DIR / "data"))
    # 用户上传原始文件存放目录
    uploads_dir: str = os.getenv("UPLOADS_DIR", str(BASE_DIR / "data" / "uploads"))
    # 解析后图片素材存放目录
    images_dir: str = os.getenv("IMAGES_DIR", str(BASE_DIR / "data" / "images"))
    # 预置演示数据根目录
    demo_dir: str = os.getenv("DEMO_DIR", str(BASE_DIR / "data" / "demo"))
    # 预置活动资料包目录
    demo_activities_dir: str = os.getenv(
        "DEMO_ACTIVITIES_DIR", str(BASE_DIR / "data" / "demo" / "activities")
    )
    # 推荐体验问题文件路径
    demo_questions_path: str = os.getenv(
        "DEMO_QUESTIONS_PATH", str(BASE_DIR / "data" / "demo" / "questions.json")
    )


# ───────────────────────── FastAPI 服务配置 ─────────────────────────


@dataclass
class ServerConfig:
    """FastAPI 服务配置

    本地开发默认 8000，魔搭创空间部署默认 7860。
    前端静态资源托管 frontend/dist（由 FastAPI StaticFiles 挂载）。
    """

    # 服务监听地址（默认 0.0.0.0 允许外部访问；本地开发可用 127.0.0.1）
    host: str = os.getenv("API_HOST", "0.0.0.0")
    # 服务监听端口（本地 8000，魔搭创空间 7860；通过环境变量 API_PORT 切换）
    port: int = int(os.getenv("API_PORT", "7860"))


# ───────────────────────── 日志配置 ─────────────────────────


@dataclass
class LoggingConfig:
    """日志配置

    异常统一 try/except 捕获，打印标准化日志。
    """

    # 日志级别
    level: str = os.getenv("LOG_LEVEL", "INFO")
    # 日志格式
    format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


# ───────────────────────── 全局配置聚合 ─────────────────────────


@dataclass
class Settings:
    """云策Agent 全局配置聚合类

    统一管理所有子配置，通过 settings 单例全局访问:

    使用示例:
        from config import settings
        print(settings.llm.api_key)
        print(settings.faiss.dimension)
        settings.ensure_directories()
    """

    app: AppInfo = field(default_factory=AppInfo)
    llm: LLMConfig = field(default_factory=LLMConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    faiss: FAISSConfig = field(default_factory=FAISSConfig)
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig)
    chunk: ChunkConfig = field(default_factory=ChunkConfig)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    upload: UploadConfig = field(default_factory=UploadConfig)
    sse: SSEConfig = field(default_factory=SSEConfig)
    pagination: PaginationConfig = field(default_factory=PaginationConfig)
    context: ContextConfig = field(default_factory=ContextConfig)
    paths: DataPathConfig = field(default_factory=DataPathConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)

    # 是否启用快速体验模式（预置数据，免上传体验）
    demo_mode: bool = os.getenv("DEMO_MODE", "true").lower() == "true"

    def ensure_directories(self) -> None:
        """确保所有必要数据目录存在，不存在则自动创建

        在应用启动时调用，避免因目录缺失导致文件写入失败。
        """
        dir_paths = [
            self.paths.data_dir,
            self.paths.uploads_dir,
            self.paths.images_dir,
            self.paths.demo_dir,
            self.paths.demo_activities_dir,
        ]
        for dir_path in dir_paths:
            Path(dir_path).mkdir(parents=True, exist_ok=True)


# 全局配置单例
settings = Settings()
