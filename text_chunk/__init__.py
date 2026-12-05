"""text_chunk 双层分块模块包

自研递归分割器实现父子双层分块，脱离 LangChain 版本依赖。
是向量嵌入、混合检索的上游数据准备模块。

模块组成:
    - Document: 文档分块数据结构（兼容 langchain_core.documents.Document 接口）
    - RecursiveTextSplitter: 自研递归文本分割器
    - ChunkManager: 双层父子分块管理器

历史避坑:
    禁止使用 chunk 作为目录名，与 Python 内置库 chunk 冲突，
    导致 PaddleOCR 导入失败。统一命名 text_chunk。
"""

from text_chunk.chunk_manager import ChunkManager, Document, RecursiveTextSplitter

__all__ = ["ChunkManager", "Document", "RecursiveTextSplitter"]
