"""vector_store FAISS 向量库管理模块包

全局文件互斥锁保护并发读写，向量维度硬绑定 768，
文档元数据完整持久化，和 text_chunk 父子块元数据结构一致。

是 embedding 向量化与 retrieve 混合检索之间的持久化桥梁。

模块组成:
    - FAISSStore: FAISS-CPU 向量库管理 + 文件互斥锁
"""

from vector_store.faiss_store import FAISSStore

__all__ = ["FAISSStore"]
