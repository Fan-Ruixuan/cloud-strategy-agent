"""API 层 HTTP 接口测试（SSE 流式 + 同步调试）

覆盖:
    - GET  /api/health        心跳检测
    - POST /api/qa/stream     SSE 正常流 / 空 query / 无检索结果 / LLM 异常
    - POST /api/qa/sync       同步正常返回 / 无检索结果

使用 FastAPI TestClient + dependency_overrides 注入真实 QAEngine（携带 Fake），
进程内测试 SSE 协议转换，无需启动真实服务、无需 faiss/torch/BGE。

运行: python tests/test_api_http.py  或  pytest tests/test_api_http.py
依赖: httpx、fastapi、sse-starlette
"""

import json
import sys
import traceback
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.app import create_app
from api.deps import get_qa_engine
from tests.fakes import (
    FakeHttpClient,
    FakeRetriever,
    FakeResponse,
    make_doc,
    make_engine,
    request_for_error,
    sse_lines,
)

try:
    from fastapi.testclient import TestClient
except ImportError as e:  # pragma: no cover
    raise SystemExit(f"HTTP 测试需安装 fastapi: {e}")


def make_client(engine):
    """创建 TestClient，用指定 engine 覆盖 get_qa_engine 依赖

    每个 TestClient 实例使用独立事件循环（portal）。sse-starlette 的
    AppStatus.should_exit_event 为模块级 anyio.Event，首请求时绑定到当前循环，
    后续 TestClient 在新循环上调用 wait() 会抛 'bound to a different event loop'。
    此处重置为 None，令其在每个 TestClient 的新循环上按需重建，避免跨循环冲突。
    属测试基础设施补丁，不改动 qa_routes.py 业务代码。
    """
    from sse_starlette.sse import AppStatus

    AppStatus.should_exit_event = None
    app = create_app()
    app.dependency_overrides[get_qa_engine] = lambda: engine
    return TestClient(app)


def parse_sse_events(text: str):
    """解析 SSE 文本流为事件列表 [{"event":..., "data":...}]

    sse-starlette 实际以 CRLF（\r\n）作为行结束符，事件块以空行（\r\n\r\n）分隔。
    先将 \r\n 规范化为 \n 再 split，避免 CRLF 下 split("\n\n") 无法切分
    导致整段被当作单块、逐行覆盖仅保留最后一个事件。
    """
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        block = block.strip()
        if not block:
            continue
        evt = {}
        for line in block.split("\n"):
            if line.startswith("event:"):
                evt["event"] = line[len("event:"):].strip()
            elif line.startswith("data:"):
                raw = line[len("data:"):].strip()
                try:
                    evt["data"] = json.loads(raw)
                except json.JSONDecodeError:
                    evt["data"] = raw
        if "event" in evt:
            events.append(evt)
    return events


def _normal_engine():
    return make_engine(
        FakeRetriever(results=[make_doc("child_0_1")]),
        FakeHttpClient(response=FakeResponse(sse_lines(["根据资料", "拉新渠道是社群"]))),
    )


# ───────────── 心跳检测 ─────────────
def test_health():
    client = make_client(_normal_engine())
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"


# ───────────── SSE 正常流 ─────────────
def test_sse_normal_flow():
    client = make_client(_normal_engine())
    resp = client.post("/api/qa/stream", json={"query": "拉新渠道", "top_k": 5})
    assert resp.status_code == 200
    events = parse_sse_events(resp.text)
    types = [e["event"] for e in events]
    # 完整事件序列
    assert "retrieval" in types
    assert "thinking" in types
    assert "content" in types
    assert types[-1] == "done"
    # content 分片拼接为完整回答
    content_text = "".join(
        e["data"]["text"] for e in events if e["event"] == "content"
    )
    assert content_text == "根据资料拉新渠道是社群"
    # retrieval/done 携带 references
    assert "references" in events[0]["data"]


# ───────────── SSE 空 query ─────────────
def test_sse_empty_query():
    engine = make_engine(
        FakeRetriever(results=[make_doc("child_0_1")]),
        FakeHttpClient(),
        api_key="",
    )
    client = make_client(engine)
    resp = client.post("/api/qa/stream", json={"query": ""})
    events = parse_sse_events(resp.text)
    assert len(events) == 1
    assert events[0]["event"] == "error"
    assert "不能为空" in events[0]["data"]["message"]


# ───────────── SSE 无检索结果 ─────────────
def test_sse_empty_results():
    engine = make_engine(FakeRetriever(results=[]), FakeHttpClient())
    client = make_client(engine)
    resp = client.post("/api/qa/stream", json={"query": "问题"})
    events = parse_sse_events(resp.text)
    types = [e["event"] for e in events]
    assert types[-1] == "error"
    assert "未检索到" in events[-1]["data"]["message"]
    assert "content" not in types


# ───────────── SSE LLM 网络异常 ─────────────
def test_sse_llm_error():
    engine = make_engine(
        FakeRetriever(results=[make_doc("child_0_1")]),
        FakeHttpClient(
            stream_raises=httpx.RequestError("conn refused", request=request_for_error())
        ),
    )
    client = make_client(engine)
    resp = client.post("/api/qa/stream", json={"query": "问题"})
    events = parse_sse_events(resp.text)
    types = [e["event"] for e in events]
    assert "retrieval" in types
    assert types[-1] == "error"
    assert "连接失败" in events[-1]["data"]["message"]


# ───────────── 同步接口正常返回 ─────────────
def test_sync_normal():
    client = make_client(_normal_engine())
    resp = client.post("/api/qa/sync", json={"query": "拉新渠道"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["answer"] == "根据资料拉新渠道是社群"
    assert body["finished"] is True
    assert body["error"] is None
    assert len(body["references"]) == 1
    assert body["references"][0]["chunk_id"] == "child_0_1"


# ───────────── 同步接口无检索结果 ─────────────
def test_sync_empty_results():
    engine = make_engine(FakeRetriever(results=[]), FakeHttpClient())
    client = make_client(engine)
    resp = client.post("/api/qa/sync", json={"query": "问题"})
    body = resp.json()
    assert body["finished"] is False
    assert body["error"] is not None
    assert "未检索到" in body["error"]
    assert body["answer"] == ""


if __name__ == "__main__":
    tests = [
        (name, obj)
        for name, obj in sorted(globals().items())
        if name.startswith("test_") and callable(obj)
    ]
    passed, failed = 0, 0
    print("=" * 50)
    print("API 层 HTTP 接口测试")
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
