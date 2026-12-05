"""知识库构建与管理包

唯一写入入口:
    - builder.KnowledgeBuilder
      * register_uploaded_file(activity_id, ...)  -> FileRecord
      * build(activity_id)                         -> BuildResponse
      * delete_file(activity_id, filename)         -> bool
      * (status / files 查询走 state_store)

不改动存量源码；仅通过公开方法调用:
    preprocess.TextProcessor / preprocess.ImageProcessor
    -> text_chunk.ChunkManager
    -> embedding.EmbeddingManager
    -> vector_store.FAISSStore (add_documents / rebuild / clear / save)
    -> retrieve.Retriever (add_documents / rebuild)
"""

from knowledge.builder import KnowledgeBuilder
from knowledge.models import Activity, BuildPhase, BuildProgress, BuildResponse, FileRecord, FileStatus, KBStatus, UploadFileResponse
from knowledge.state_store import KBStateStore

__all__ = [
    "KnowledgeBuilder",
    "KBStateStore",
    "Activity",
    "FileRecord",
    "FileStatus",
    "KBStatus",
    "BuildPhase",
    "BuildProgress",
    "BuildResponse",
    "UploadFileResponse",
]
