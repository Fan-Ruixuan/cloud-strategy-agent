"""知识库单元测试：Fake 注入下的 build/delete/状态持久化

无需 faiss/torch/BGE/PaddleOCR 即可运行（仅需 pydantic）。
使用 Fake FAISS / Fake EmbeddingManager / Fake ChunkManager，验证:
    - register_uploaded_file 登记正确
    - build 流程（解析模拟→分块模拟→嵌入模拟→原子 rebuild）
    - delete_file 触发 rebuild（或空库 clear）
    - state_store 三份状态对齐 + 重启还原

运行: python tests/test_kb_unit.py  或  pytest tests/test_kb_unit.py
"""

import shutil
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from knowledge.builder import KnowledgeBuilder
from knowledge.models import FileStatus
from knowledge.state_store import KBStateStore


# ───────────────────── Fake 组件 ─────────────────────
class FakeFAISS:
    def __init__(self):
        self.docs: List[dict] = []
        self.vecs: List[Any] = []

    def rebuild(self, embeddings, documents):
        self.vecs = list(embeddings)
        self.docs = [
            {"page_content": d.page_content, "metadata": dict(d.metadata)}
            for d in documents
        ]

    def clear(self):
        self.vecs = []
        self.docs = []

    def save(self):
        pass

    @property
    def total(self):
        return len(self.docs)


class FakeRetriever:
    def __init__(self, faiss):
        self.faiss_store = faiss
        self.corpus: List[list] = []

    def rebuild(self):
        self.corpus = [list(d["page_content"]) for d in self.faiss_store.docs]

    def clear(self):
        self.corpus = []

    @property
    def total(self):
        return len(self.corpus)


class FakeChunkManager:
    """伪造分块：每文件产出 2 父块 × (1 父 + 2 子) = 6 Documents"""

    def split_text(self, text, source="", source_type="text"):
        from text_chunk.chunk_manager import Document  # 仅借用 Document 结构

        def _make_doc(cid, ctype, pid, content):
            md = dict(
                chunk_type=ctype,
                chunk_id=cid,
                parent_id=pid,
                child_ids=[],
                source=source,
                source_type=source_type,
                activity_id=None,
                file_id=None,
                tags=[],
                page_or_position=None,
            )
            return Document(page_content=content, metadata=md)

        docs = []
        seg_len = max(1, min(50, len(text) // 2 or 1))
        for pi in range(2):
            parent_text = text[pi * seg_len : (pi + 1) * seg_len] or text[:seg_len]
            parent = _make_doc(f"parent_{pi}", "parent", None, parent_text)
            docs.append(parent)
            half = max(1, len(parent_text) // 2 or 1)
            for ci in range(2):
                child_text = (
                    parent_text[ci * half : (ci + 1) * half] or parent_text[:half]
                )
                child = _make_doc(
                    f"child_{pi}_{ci}", "child", f"parent_{pi}", child_text
                )
                docs.append(child)
                parent.metadata["child_ids"].append(f"child_{pi}_{ci}")
        return docs


class FakeEmbeddingManager:
    def embed_documents(self, documents):
        import numpy as np

        rng = np.random.default_rng(42)
        return [rng.normal(size=768).astype("float32") for _ in documents]


class FakeTextProcessor:
    def process_file(self, path):
        return Path(path).read_text(encoding="utf-8")


class FakeImageProcessor:
    def process_image(self, path):
        return {
            "type": "flowchart",
            "content": f"图片结构化描述: {Path(path).name} 含渠道 社群 公众号",
            "source": str(path),
        }


def _make_builder(tmpdir: Path):
    """装配 Fake 版 builder"""
    state_file = tmpdir / "state.json"
    store = KBStateStore(state_file=state_file)
    faiss = FakeFAISS()
    retriever = FakeRetriever(faiss)
    emb = FakeEmbeddingManager()
    b = KnowledgeBuilder(
        state_store=store,
        faiss_store=faiss,
        embedding_manager=emb,
        retriever=retriever,
    )
    # 覆盖延迟初始化器
    b._text_processor = FakeTextProcessor()
    b._image_processor = FakeImageProcessor()
    b._chunk_manager = FakeChunkManager()
    return b, store, faiss


def _write_txt(tmpdir: Path, name: str, content: str):
    p = tmpdir / name
    p.write_text(content, encoding="utf-8")
    return p


# ───────────────────── 测试用例 ─────────────────────
def test_register_and_build_success():
    """上传 → build：状态机正确迁移，向量库有数据"""
    tmpdir = Path(tempfile.mkdtemp())
    try:
        b, store, faiss = _make_builder(tmpdir)
        p = _write_txt(
            tmpdir,
            "a.txt",
            "本次活动的拉新渠道为社群和公众号。预算5万，周期30天。人群18-35岁女性。",
        )
        rec = b.register_uploaded_file(
            activity_id="act1",
            file_id="f1",
            filename="a.txt",
            file_type="txt",
            size_bytes=p.stat().st_size,
            saved_path=p,
        )
        assert rec.parse_status == FileStatus.PENDING
        assert store.files_by_activity("act1")[0].file_id == "f1"

        report = b.build("act1")
        assert report.ok is True, report.error
        assert report.new_chunks == 6                          # 2 父 × (1父+2子) = 6
        assert faiss.total == 6                              # 原子 rebuild 后有数据

        rec2 = store.files_by_activity("act1")[0]
        assert rec2.parse_status == FileStatus.READY
        assert rec2.chunk_count == 6
        assert "拉新渠道" in rec2.summary
        assert store.build_for("act1").phase.value == "done"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_build_empty_files_returns_error():
    """无文件 build → 返回结构化错误（不 crash）"""
    tmpdir = Path(tempfile.mkdtemp())
    try:
        b, store, faiss = _make_builder(tmpdir)
        report = b.build("act-empty")
        assert report.ok is False
        assert "没有任何文件" in report.error
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_delete_file_clears_library_if_no_remain():
    """删除最后一个文件 → 向量库被 clear（经验 #1219750 清理残留索引）"""
    tmpdir = Path(tempfile.mkdtemp())
    try:
        b, store, faiss = _make_builder(tmpdir)
        p = _write_txt(tmpdir, "a.txt", "测试内容")
        b.register_uploaded_file("act1", "f1", "a.txt", "txt", 100, p)
        b.build("act1")
        assert faiss.total > 0

        ok = b.delete_file("act1", "a.txt")
        assert ok is True
        assert faiss.total == 0, "删除最后文件后向量库应清空"
        assert store.get_file_by_name("act1", "a.txt") is None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_state_persist_reload():
    """knowledge_state.json 重启后正确还原"""
    tmpdir = Path(tempfile.mkdtemp())
    try:
        b, store, faiss = _make_builder(tmpdir)
        p = _write_txt(tmpdir, "a.txt", "活动目标：提升 30% 复购率")
        rec = b.register_uploaded_file("act1", "f1", "a.txt", "txt", 100, p)
        b.build("act1")
        assert store.files_by_activity("act1")[0].parse_status == FileStatus.READY

        # 模拟重启：new state_store 从同一路径读
        store2 = KBStateStore(state_file=tmpdir / "state.json")
        files = store2.files_by_activity("act1")
        assert len(files) == 1
        assert files[0].parse_status == FileStatus.READY
        assert files[0].file_id == rec.file_id
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    tests = [
        (name, obj)
        for name, obj in sorted(globals().items())
        if name.startswith("test_") and callable(obj)
    ]
    passed = failed = 0
    print("=" * 50)
    print("知识库单元测试（build/delete/状态持久化）")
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
