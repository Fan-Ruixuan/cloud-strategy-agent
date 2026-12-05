"""混合检索模块

BM25(权重0.4) + 向量语义(权重0.6) 双路召回 + RRF 倒数排名融合。
字符级中文分词构建 BM25 索引，两路各自产生排名后按 RRF 融合，
按综合得分排序返回 topK 结果，检索后自动关联父块补充完整上下文。

复用基准工程混合检索核心逻辑（禁止重构）:
    1. BM25Okapi 字符级中文分词 + 关键词召回；
    2. FAISSStore.search 向量语义召回；
    3. RRF 倒数排名融合排序（Reciprocal Rank Fusion）。

兼容性适配:
    - BM25 索引路径、top_k、两路权重、候选倍数全部从 config 读取；
    - 输入兼容原始查询文本，输出统一标准化检索结果结构；
    - 检索结果携带完整 Document 元数据，保留父子 chunk 关联信息；
    - 子块自动向上扩展父块内容，为 qa 问答引擎提供完整上下文。

历史避坑:
    - BM25 与 FAISS 索引不同步：文档数不一致时自动重建 BM25；
    - 向量召回失败：降级为仅 BM25 召回，保证检索可用性；
    - 分数量纲差异 / 小语料负 IDF：RRF 只依赖排名，规避 BM25 负分与
      min-max 归一化把弱命中拉成满分的问题；
    - 单路召回为空：RRF 天然兼容，无需对另一路权重做重归一化。
"""

import logging
import pickle
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from rank_bm25 import BM25Okapi

from config import settings
from text_chunk import Document

logger = logging.getLogger(__name__)

# RRF 平滑常数（经验值 60，抑制头部排名差距过大）
RRF_K = 60


class Retriever:
    """混合检索器

    BM25 + 向量双路召回 + RRF 倒数排名融合。
    检索后自动关联父块，为 qa 问答引擎提供完整上下文。

    依赖（依赖注入）:
        faiss_store: vector_store.FAISSStore 实例（向量检索 + 文档元数据）
        embedding_manager: embedding.EmbeddingManager 实例（查询向量化）

    对外接口:
        add_documents(documents) — 同步更新 BM25 索引（FAISS 入库后调用）
        retrieve(query, top_k)   — 混合检索入口
        search(query, top_k)     — retrieve 别名（兼容上层调用习惯）
        rebuild()                — 从 FAISSStore 全量重建 BM25 索引
        clear()                  — 清空 BM25 索引

    管线衔接:
        上游: text_chunk.Document → FAISSStore.add_documents → Retriever.add_documents
        下游: Retriever.retrieve → qa.QAEngine 问答上下文构建
    """

    def __init__(self, faiss_store: Any, embedding_manager: Any):
        """初始化混合检索器

        从 config 读取检索参数，加载或构建 BM25 索引。

        Args:
            faiss_store: FAISSStore 实例（提供向量检索和文档元数据）
            embedding_manager: EmbeddingManager 实例（查询文本向量化）
        """
        self.faiss_store = faiss_store
        self.embedding_manager = embedding_manager

        # 从 config 读取检索参数（禁止硬编码）
        self.bm25_weight = settings.retrieval.bm25_weight
        self.vector_weight = settings.retrieval.vector_weight
        self.top_k = settings.retrieval.top_k
        self.candidate_multiplier = settings.retrieval.candidate_multiplier
        self.bm25_index_path = Path(settings.retrieval.bm25_index_path)

        # BM25 索引持久化文件
        bm25_path_prefix = str(self.bm25_index_path)
        self.bm25_file = Path(bm25_path_prefix + ".bm25")

        # BM25 索引状态
        self.bm25: Optional[BM25Okapi] = None
        self.corpus: List[List[str]] = []

        # 线程安全锁（保护 BM25 索引读写）
        self._lock = threading.Lock()

        # 尝试加载已有 BM25 索引
        self._load_or_build_bm25()

        logger.info(
            "Retriever 初始化完成 | BM25权重: %.1f | 向量权重: %.1f | "
            "top_k: %d | 候选倍数: %d | 语料数: %d",
            self.bm25_weight,
            self.vector_weight,
            self.top_k,
            self.candidate_multiplier,
            len(self.corpus),
        )

    # ───────────────── 内部方法 ─────────────────

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        """字符级中文分词

        将文本拆分为单个字符列表，适用于 BM25 索引构建和查询。
        中英文混合文本均可处理，无需额外分词库。

        Returns:
            字符列表
        """
        return list(text)

    def _load_or_build_bm25(self) -> None:
        """从磁盘加载 BM25 索引，或从 FAISSStore 文档构建

        加载后自动校验与 FAISSStore 的同步性，不一致时重建。
        """
        with self._lock:
            if self.bm25_file.exists():
                try:
                    with open(self.bm25_file, "rb") as f:
                        data = pickle.load(f)
                    self.corpus = data.get("corpus", [])
                    self.bm25 = BM25Okapi(self.corpus) if self.corpus else None
                    logger.info(
                        "BM25 索引加载完成 | 语料数: %d", len(self.corpus)
                    )

                    # 同步校验：BM25 语料数与 FAISS 向量数必须一致
                    if len(self.corpus) != self.faiss_store.total:
                        logger.warning(
                            "BM25 语料数 (%d) 与 FAISS 向量数 (%d) 不一致，重建索引",
                            len(self.corpus),
                            self.faiss_store.total,
                        )
                        self._rebuild_bm25_locked()
                    return
                except Exception as e:
                    logger.error("BM25 索引加载失败: %s", e)

            self._rebuild_bm25_locked()

    def _rebuild_bm25_locked(self) -> None:
        """从 FAISSStore 文档全量重建 BM25 索引（调用方需持锁）

        遍历 FAISSStore 中所有文档，逐条字符级分词后构建 BM25Okapi 索引。
        """
        total = self.faiss_store.total
        if total == 0:
            self.corpus = []
            self.bm25 = None
            logger.info("FAISS 为空，BM25 索引未构建")
            return

        corpus: List[List[str]] = []
        for i in range(total):
            doc = self.faiss_store.get_document(i)
            if doc:
                corpus.append(self._tokenize(doc["page_content"]))
            else:
                corpus.append([])

        self.corpus = corpus
        self.bm25 = BM25Okapi(self.corpus)
        self._save_bm25_locked()

        logger.info("BM25 索引重建完成 | 语料数: %d", len(self.corpus))

    def _save_bm25_locked(self) -> None:
        """持久化 BM25 索引到磁盘（调用方需持锁）

        将分词语料序列化到 .bm25 文件，加载时重建 BM25Okapi 实例。
        """
        self.bm25_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.bm25_file, "wb") as f:
            pickle.dump({"corpus": self.corpus}, f)
        logger.debug("BM25 索引持久化完成 | 语料数: %d", len(self.corpus))

    # ───────────────── 对外公开方法 ─────────────────

    def add_documents(self, documents: List[Document]) -> None:
        """同步更新 BM25 索引（FAISS 入库后调用）

        管线衔接:
            上游: FAISSStore.add_documents() 入库后同步调用，
            确保 BM25 索引与 FAISS 向量库文档一致。

        Args:
            documents: 新增的 Document 对象列表
        """
        with self._lock:
            for doc in documents:
                self.corpus.append(self._tokenize(doc.page_content))

            self.bm25 = BM25Okapi(self.corpus) if self.corpus else None
            self._save_bm25_locked()

        logger.info(
            "BM25 索引更新完成 | 新增: %d | 总计: %d",
            len(documents),
            len(self.corpus),
        )

    def rebuild(self) -> None:
        """从 FAISSStore 全量重建 BM25 索引

        用于知识库重建后同步 BM25 索引。
        """
        with self._lock:
            self._rebuild_bm25_locked()

    def clear(self) -> None:
        """清空 BM25 索引"""
        with self._lock:
            self.corpus = []
            self.bm25 = None
            self._save_bm25_locked()

        logger.info("BM25 索引已清空")

    def retrieve(
        self,
        query: str,
        top_k: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """混合检索入口

        BM25 + 向量双路召回 → RRF 倒数排名融合 → 父块扩展。

        管线衔接:
            上游: 原始查询文本（用户输入 / qa 模块传入）
            下游: 标准化检索结果列表 → qa.QAEngine 上下文构建

        核心流程（禁止重构）:
            1. BM25 字符级分词 + get_scores 关键词召回（按词项交集判定命中）；
            2. EmbeddingManager 向量化查询 + FAISSStore.search 向量召回；
            3. RRF 倒数排名融合（bm25_weight + vector_weight）；
            4. 按融合得分降序取 top_k；
            5. 子块自动关联父块内容（get_document_by_chunk_id）。

        Args:
            query: 原始查询文本
            top_k: 返回结果数，None 时从 config 读取

        Returns:
            标准化检索结果列表，按融合得分降序排列，每项包含:
                - score: RRF 融合得分（float, 0~1，按理论满分归一化）
                - rrf_score: RRF 原始得分（float，仅用于调试观测）
                - bm25_score: BM25 原始得分（float，可能为负）
                - vector_score: 向量原始余弦相似度（float）
                - page_content: 文本内容（str）
                - metadata: 完整元数据（dict，含父子块 ID）
                - index: FAISS 索引位置（int）
                - parent_content: 父块内容（str，仅子块有）
                - parent_metadata: 父块元数据（dict，仅子块有）
        """
        top_k = top_k or self.top_k
        candidate_k = top_k * self.candidate_multiplier

        if self.faiss_store.total == 0:
            logger.warning("FAISS 索引为空，无法检索")
            return []

        # ── 1. BM25 召回（按词项交集判定命中，规避小语料负 IDF）──
        bm25_raw: Dict[int, float] = {}
        bm25_ranked: List[int] = []
        with self._lock:
            if self.bm25 is not None and self.corpus:
                query_tokens = self._tokenize(query)
                scores = self.bm25.get_scores(query_tokens)
                query_token_set = set(query_tokens)
                # 小语料（如 1 个文件 2~3 个块）下 IDF 可能为负，get_scores
                # 全为负数，旧实现按 `score > 0` 过滤会丢弃全部命中。
                # 改为：文档词项与查询词项有交集即视为命中，再按 BM25 分数排名。
                matched = [
                    i
                    for i, tokens in enumerate(self.corpus)
                    if not query_token_set.isdisjoint(tokens)
                ]
                matched.sort(key=lambda i: scores[i], reverse=True)
                bm25_ranked = matched[:candidate_k]
                bm25_raw = {i: float(scores[i]) for i in bm25_ranked}

        # ── 2. 向量召回 ──
        vector_results: List[Dict[str, Any]] = []
        try:
            query_vector = self.embedding_manager.get_embedding(query)
            vector_results = self.faiss_store.search(query_vector, candidate_k)
        except Exception as e:
            logger.error("向量召回失败，降级为仅 BM25 检索: %s", e)

        vector_raw: Dict[int, float] = {
            r["index"]: float(r["score"]) for r in vector_results
        }
        # FAISS 已按相似度降序返回，此处显式排序保证 RRF 排名稳定
        vector_ranked = [
            r["index"]
            for r in sorted(
                vector_results, key=lambda x: x["score"], reverse=True
            )
        ]

        # ── 3. RRF 倒数排名融合 ──
        # score = Σ weight / (RRF_K + rank + 1)
        # 只依赖排名，天然兼容 BM25 负分、两路分数量纲差异与单路缺失。
        fused_scores: Dict[int, float] = {}
        for rank, idx in enumerate(bm25_ranked):
            fused_scores[idx] = fused_scores.get(idx, 0.0) + (
                self.bm25_weight / (RRF_K + rank + 1)
            )
        for rank, idx in enumerate(vector_ranked):
            fused_scores[idx] = fused_scores.get(idx, 0.0) + (
                self.vector_weight / (RRF_K + rank + 1)
            )

        # ── 4. 排序取 top_k ──
        # 理论满分：同一文档在两路均排第 1 时的 RRF 得分
        total_weight = self.bm25_weight + self.vector_weight
        max_rrf = total_weight / (RRF_K + 1) if total_weight > 0 else 1.0
        sorted_indices = sorted(
            fused_scores.keys(),
            key=lambda x: fused_scores[x],
            reverse=True,
        )[:top_k]

        # ── 5. 构建标准化结果 + 父块扩展 ──
        # 向量召回结果已有 page_content/metadata，构建缓存避免重复查询
        doc_cache: Dict[int, Dict[str, Any]] = {}
        for r in vector_results:
            doc_cache[r["index"]] = {
                "page_content": r["page_content"],
                "metadata": r["metadata"],
            }

        results: List[Dict[str, Any]] = []
        for idx in sorted_indices:
            # 获取文档（优先从缓存，否则查 FAISSStore）
            if idx in doc_cache:
                doc = doc_cache[idx]
            else:
                doc = self.faiss_store.get_document(idx)
            if doc is None:
                continue

            result: Dict[str, Any] = {
                # 归一化到 0~1：两路均排第 1 为 1.0，仅单路第 1 则等于该路权重占比
                "score": min(fused_scores[idx] / max_rrf, 1.0),
                "rrf_score": fused_scores[idx],
                "bm25_score": bm25_raw.get(idx, 0.0),
                "vector_score": vector_raw.get(idx, 0.0),
                "page_content": doc["page_content"],
                "metadata": doc["metadata"],
                "index": idx,
            }

            # 父块扩展：子块自动关联父块内容，补齐完整上下文
            metadata = doc["metadata"]
            if metadata.get("chunk_type") == "child":
                parent_id = metadata.get("parent_id")
                if parent_id:
                    parent_doc = self.faiss_store.get_document_by_chunk_id(
                        parent_id
                    )
                    if parent_doc:
                        result["parent_content"] = parent_doc["page_content"]
                        result["parent_metadata"] = parent_doc["metadata"]

            results.append(result)

        logger.info(
            "混合检索完成 | 查询: %s | BM25候选: %d | 向量候选: %d | 返回: %d",
            query[:30] if query else "",
            len(bm25_ranked),
            len(vector_ranked),
            len(results),
        )

        return results

    def search(
        self,
        query: str,
        top_k: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """retrieve 别名（兼容上层调用习惯）"""
        return self.retrieve(query, top_k)

    @property
    def total(self) -> int:
        """BM25 索引中的语料总数"""
        with self._lock:
            return len(self.corpus)
