"""知识库 Pydantic 数据模型

严格对齐:
    - 项目方案 9.3 节「文件对象」「活动对象」字段
    - 前端文档 3.2 KBStatus / KnowledgeFile 响应预期
字段保持英文 snake_case（TS 端用 camelCase 转换统一走 useApiClient 序列化约定）。
"""

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class FileStatus(str, Enum):
    """文件状态机"""

    PENDING = "pending"          # 上传成功，待解析
    PARSING = "parsing"          # 解析中（Text/ImageProcessor）
    CHUNKED = "chunked"          # 分块完成
    EMBEDDING = "embedding"      # 向量化中
    READY = "ready"              # 已入向量库，可检索
    FAILED = "failed"            # 失败（附 error 字段）


class BuildPhase(str, Enum):
    """构建阶段（status 端点 phase 字段）"""

    IDLE = "idle"
    PARSING = "parsing"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    SAVING = "saving"
    DONE = "done"


class FileRecord(BaseModel):
    """文件记录（对齐方案 9.3「文件对象」）"""

    file_id: str
    name: str
    activity_id: str
    file_type: str                                      # txt/md/pdf/docx/png/jpg/jpeg
    source_type: str = Field(..., pattern=r"^(text|image)$")
    size_bytes: int
    upload_time: datetime
    parse_status: FileStatus = FileStatus.PENDING
    chunk_count: int = 0                                # 分块后产出的 (父+子) 总块数
    summary: str = ""                                    # 前 200 字符摘要
    error: Optional[str] = None
    raw_path: str


class Activity(BaseModel):
    """活动档案（对齐方案 9.3「活动对象」，首批必填字段做默认值，允许后续扩展）"""

    activity_id: str
    name: str
    goal: str = ""
    activity_type: str = "运营活动"
    target_audience: str = ""
    channels: List[str] = []
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    budget: Optional[float] = None
    core_mechanism: str = ""
    status: str = "draft"                                # draft / running / closed
    metrics: dict = {}
    review_conclusion: str = ""
    created_at: datetime
    user_id: str = "admin"


class BuildProgress(BaseModel):
    """build 进度快照"""

    total_files: int = 0
    completed_files: int = 0
    current_file: Optional[str] = None
    total_chunks: int = 0
    completed_chunks: int = 0
    phase: BuildPhase = BuildPhase.IDLE
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class KBStatus(BaseModel):
    """GET /api/knowledge-base/status 响应

    前端 TS 字段名约定: vector_indexed / files
    """

    activity_id: str
    files: List[FileRecord] = []
    vector_indexed: int = 0                                # FAISSStore.total（property）
    bm25_indexed: int = 0                                  # Retriever.total（property）
    build: BuildProgress = BuildProgress()
    updated_at: Optional[str] = None


class UploadFileResponse(BaseModel):
    """POST /api/knowledge-base/upload 返回（每文件一条记录）"""

    file_id: str
    name: str
    size_bytes: int
    file_type: str
    parse_status: FileStatus
    activity_id: str
    message: str


class BuildResponse(BaseModel):
    """POST /api/knowledge-base/build 返回"""

    activity_id: str
    ok: bool
    files_processed: int
    new_chunks: int
    vector_indexed: int
    bm25_indexed: int
    error: Optional[str] = None
