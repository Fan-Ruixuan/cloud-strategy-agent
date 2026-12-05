"""Retriever RRF 融合单元测试

不依赖 faiss/torch/BGE/PaddleOCR：Fake FAISSStore + Fake EmbeddingManager，
验证:
    1. 小语料 BM25 负分仍能召回（旧实现 `score > 0` 会全部丢弃）
    2. 单路为空（BM25 无命中）时向量路仍可正常返回
    3. 双路命中的文档排名优于仅单路命中的文档
    4. 空索引返回空列表

运行: python tests/test_retriever_unit.py
"""

import shutil
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import settings
from retrieve.retriever import Retriever


# ───────────────────── Fake 组件 ─────────────────────
class FakeEmbeddingManager:
    """向量化查询（内容无关，测试不涉及真实语义）"""

    def get_embedding(self, text: str) -> List[float]:
        return [0.0] * 8


class FakeFaissStore:
    """模拟 FAISSStore 的检索与文档读取接口"""

    def __init__(
        self,
        docs: Dict[int, Dict[str, Any]],
        search_results: List[Dict[str, Any]] | None = None,
    ):
        self.docs = docs
        self.search_results = search_results or []
        self.total = len(docs)

    def search(self, query_vector: List[float], top_k: int):
        return list(self.search_results)[:top_k]

    def get_document(self, idx: int):
        return self.docs.get(idx)

    def get_document_by_chunk_id(self, chunk_id: str):
        for doc in self.docs.values():
            if doc["metadata"].get("chunk_id") == chunk_id:
                return doc
        return None


def _doc(chunk_id: str, content: str) -> Dict[str, Any]:
    return {
        "page_content": content,
        "metadata": {
            "chunk_id": chunk_id,
            "chunk_type": "child",
            "parent_id": None,
            "source": "f.txt",
            "source_type": "text",
        },
    }


def _hit(idx: int, score: float, doc: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "index": idx,
        "score": score,
        "page_content": doc["page_content"],
        "metadata": doc["metadata"],
    }


def _make_retriever(
    tmpdir: Path,
    docs: Dict[int, Dict[str, Any]],
    search_results: List[Dict[str, Any]] | None = None,
):
    """构造 Retriever，并把 BM25 持久化路径指向临时目录（避免污染 data/）"""
    old_path = settings.retrieval.bm25_index_path
    settings.retrieval.bm25_index_path = str(tmpdir / "bm25_index")
    try:
        store = FakeFaissStore(docs, search_results)
        retriever = Retriever(store, FakeEmbeddingManager())
    finally:
        settings.retrieval.bm25_index_path = old_path
    return retriever


# ───────────────────── 测试用例 ─────────────────────
def test_small_corpus_negative_bm25_still_recalled():
    """小语料 BM25 全负分时，仍应按词项交集召回（回归旧实现 >0 过滤丢失全部）"""
    tmpdir = Path(tempfile.mkdtemp())
    try:
        docs = {
            0: _doc("child_0_0", "本次活动的拉新渠道包括社群裂变和公众号推文"),
            1: _doc("child_0_1", "本次活动的拉新渠道包括信息流广告投放"),
        }
        retriever = _make_retriever(tmpdir, docs, search_results=[])

        results = retriever.retrieve("本次活动的拉新渠道有哪些？", top_k=5)

        assert results, "小语料 BM25 负分不应导致命中被全部丢弃"
        # 证明这正是旧实现过滤掉的负分场景
        assert all(item["bm25_score"] < 0 for item in results)
        assert {
            item["metadata"]["chunk_id"] for item in results
        } == {"child_0_0", "child_0_1"}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_vector_only_when_bm25_misses():
    """BM25 无词项交集（单路为空）时，向量召回仍正常返回并按权重复原"""
    tmpdir = Path(tempfile.mkdtemp())
    try:
        docs = {
            0: _doc("child_x", "完全无关的中文内容"),
            1: _doc("child_y", "另一段无关文本"),
        }
        retriever = _make_retriever(
            tmpdir, docs, search_results=[_hit(0, 0.9, docs[0])]
        )

        results = retriever.retrieve("zzz", top_k=5)

        assert len(results) == 1
        assert results[0]["metadata"]["chunk_id"] == "child_x"
        # 仅向量路排第 1：RRF 归一化得分应等于向量权重占比 0.6
        assert abs(results[0]["score"] - 0.6) < 1e-9
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_both_paths_rank_above_single_path():
    """双路同时命中的文档，排名应优于仅单路命中的文档"""
    tmpdir = Path(tempfile.mkdtemp())
    try:
        docs = {
            0: _doc("d0", "拉新渠道社群"),
            1: _doc("d1", "拉新渠道公众号"),
            2: _doc("d2", "完全无关内容"),
        }
        # 向量路：d1 > d0 > d2
        search_results = [
            _hit(1, 0.8, docs[1]),
            _hit(0, 0.7, docs[0]),
            _hit(2, 0.1, docs[2]),
        ]
        retriever = _make_retriever(tmpdir, docs, search_results=search_results)

        results = retriever.retrieve("拉新渠道", top_k=3)
        ids = [item["metadata"]["chunk_id"] for item in results]

        assert len(results) == 3
        assert ids[-1] == "d2", "仅向量命中的文档应排在双路命中之后"
        assert set(ids[:2]) == {"d0", "d1"}
        assert all(0 < item["score"] <= 1 for item in results)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_empty_index_returns_empty():
    """空索引直接返回空列表，不触发异常"""
    tmpdir = Path(tempfile.mkdtemp())
    try:
        retriever = _make_retriever(tmpdir, {}, search_results=[])
        assert retriever.retrieve("任意问题") == []
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    tests = [
        ("test_small_corpus_negative_bm25_still_recalled", test_small_corpus_negative_bm25_still_recalled),
        ("test_vector_only_when_bm25_misses", test_vector_only_when_bm25_misses),
        ("test_both_paths_rank_above_single_path", test_both_paths_rank_above_single_path),
        ("test_empty_index_returns_empty", test_empty_index_returns_empty),
    ]
    passed = failed = 0
    print("=" * 50)
    print("Retriever RRF 融合单元测试")
    print("=" * 50)
    for name, fn in tests:
        try:
            fn()
            print(f"  PASS  {name}")
            passed += 1
        except Exception:
            print(f"  FAIL  {name}")
            traceback.print_exc()
            failed += 1
    print("-" * 50)
    print(f"结果: {passed} 通过 / {failed} 失败 / 共 {len(tests)} 项")
    sys.exit(0 if failed == 0 else 1)
