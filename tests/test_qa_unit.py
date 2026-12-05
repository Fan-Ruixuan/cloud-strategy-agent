"""QAEngine 逻辑单元测试（6 场景）

覆盖:
    1. 空 query          → error 事件「查询内容不能为空」
    2. 无检索结果        → error 事件「未检索到」
    3. LLM 网络异常      → error 事件「连接失败」
    4. 重复 chunk 去重   → 同 chunk_id 仅保留高分
    5. 上下文超长截断    → _build_context 按 max_context_tokens 截断
    6. update_config 热更新 → 运行时线程安全切换配置

运行: python tests/test_qa_unit.py  或  pytest tests/test_qa_unit.py
依赖: 仅需 httpx（不依赖 faiss/torch/BGE）
"""

import sys
import threading
import traceback
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qa.qa_engine import CHAR_PER_TOKEN_ESTIMATE, CONTEXT_SAFE_MARGIN_TOKENS
from tests.fakes import (
    FakeHttpClient,
    FakeRetriever,
    FakeResponse,
    make_doc,
    make_engine,
    request_for_error,
    sse_lines,
)


# ───────────── 场景1：空 query ─────────────
def test_empty_query():
    """空 query 应在 API Key 检查之前返回 error 事件"""
    engine = make_engine(
        FakeRetriever(results=[make_doc("child_0_1")]),
        FakeHttpClient(),
        api_key="",  # 故意留空，验证空 query 优先返回
    )
    events = list(engine.answer("   "))
    assert len(events) == 1
    assert events[0]["event"] == "error"
    assert "不能为空" in events[0]["data"]["message"]


# ───────────── 场景2：无检索结果 ─────────────
def test_no_retrieval_results():
    """检索返回空 → error 事件「未检索到」，不应调用 LLM"""
    engine = make_engine(FakeRetriever(results=[]), FakeHttpClient())
    events = list(engine.answer("某问题", top_k=5))
    types = [e["event"] for e in events]
    assert "error" in types
    assert "未检索到" in events[-1]["data"]["message"]
    # 不应触发 LLM 生成
    assert "content" not in types
    assert "done" not in types
    assert "thinking" not in types


# ───────────── 场景3：LLM 网络异常 ─────────────
def test_llm_network_error():
    """LLM 连接异常 → retrieval/thinking 后产出 error「连接失败」"""
    retriever = FakeRetriever(results=[make_doc("child_0_1")])
    client = FakeHttpClient(
        stream_raises=httpx.RequestError("connection refused", request=request_for_error())
    )
    engine = make_engine(retriever, client)
    events = list(engine.answer("问题"))
    types = [e["event"] for e in events]
    # 检索与思考事件正常产出
    assert "retrieval" in types
    assert "thinking" in types
    # 最终为 error
    assert types[-1] == "error"
    assert "连接失败" in events[-1]["data"]["message"]
    # 无 content / done
    assert "content" not in types
    assert "done" not in types


# ───────────── 场景4：重复 chunk 去重 ─────────────
def test_duplicate_chunk_dedup():
    """同 chunk_id 不同分数 → 去重后仅保留高分条目"""
    doc_low = make_doc("child_0_1", score=0.5)
    doc_high = make_doc("child_0_1", score=0.9)
    retriever = FakeRetriever(results=[doc_low, doc_high])
    client = FakeHttpClient(response=FakeResponse(sse_lines(["回答"])))
    engine = make_engine(retriever, client)
    events = list(engine.answer("问题"))
    retrieval_evt = [e for e in events if e["event"] == "retrieval"][0]
    refs = retrieval_evt["data"]["references"]
    assert len(refs) == 1  # 去重后仅 1 条
    assert refs[0]["chunk_id"] == "child_0_1"
    assert refs[0]["score"] == 0.9  # 保留高分


# ───────────── 场景5：上下文超长截断 ─────────────
def test_context_truncation():
    """_build_context 按 max_context_tokens 截断，附加「……」标记"""
    engine = make_engine(FakeRetriever(), FakeHttpClient())
    big = "A" * 3000
    results = [
        make_doc(f"child_{i}_0", page_content=big, parent_content=big, score=0.9 - i * 0.1)
        for i in range(5)
    ]
    context = engine._build_context(results)
    max_chars = (engine.max_context_tokens - CONTEXT_SAFE_MARGIN_TOKENS) * CHAR_PER_TOKEN_ESTIMATE
    # 截断后总长不超过上限（留少量余量给「……」与分隔符）
    assert len(context) <= max_chars + 20
    # 触发了截断标记
    assert "……" in context
    # 至少包含 2 个 chunk_id（未被截断到空）
    assert context.count("child_") >= 2


# ───────────── 场景6：update_config 运行时热更新 ─────────────
def test_update_config_hot_reload():
    """update_config 线程安全切换配置；timeout 变更重建 http 客户端"""
    engine = make_engine(FakeRetriever(), FakeHttpClient())
    # 基础热更新
    engine.update_config(model_name="ernie-3.5-8k", temperature=0.7)
    assert engine.model_name == "ernie-3.5-8k"
    assert engine.temperature == 0.7
    # prompt_template 切换
    engine.update_config(prompt_template="strict_rag")
    assert engine.prompt_template == "strict_rag"
    # timeout 变更触发 http 客户端重建
    old_client = engine._client
    engine.update_config(timeout=120)
    assert engine.timeout == 120
    assert engine._client is not old_client  # 已重建


def test_update_config_thread_safety():
    """并发 update_config 不应抛异常（线程锁保护）"""
    engine = make_engine(FakeRetriever(), FakeHttpClient())
    errors = []

    def worker():
        try:
            for i in range(50):
                engine.update_config(temperature=0.1 * (i % 5))
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors


if __name__ == "__main__":
    tests = [
        (name, obj)
        for name, obj in sorted(globals().items())
        if name.startswith("test_") and callable(obj)
    ]
    passed, failed = 0, 0
    print("=" * 50)
    print("QAEngine 单元测试（6 场景）")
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
