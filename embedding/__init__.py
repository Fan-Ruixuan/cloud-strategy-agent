"""embedding 向量嵌入管理模块包

全局统一 BGE-base-zh 768 维向量输出，避免维度不匹配入库报错。
是双层分块与 FAISS 向量库之间的向量化桥梁。

模块组成:
    - EmbeddingManager: BGE-base-zh 模型加载 + 批量向量化
"""

from embedding.embedding_manager import EmbeddingManager

__all__ = ["EmbeddingManager"]
