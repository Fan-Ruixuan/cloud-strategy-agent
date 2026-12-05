"""retrieve 混合检索模块包

BM25(权重0.4) + 向量语义(权重0.6) 双路召回 + 归一化加权融合。
是 vector_store 向量库与 qa 问答引擎之间的检索桥梁。

模块组成:
    - Retriever: BM25 + 向量混合检索器
"""

from retrieve.retriever import Retriever

__all__ = ["Retriever"]
