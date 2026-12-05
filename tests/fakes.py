"""测试用 Fake 组件：模拟 Retriever 与 httpx 流式客户端

使 QAEngine 单元测试与 API HTTP 测试无需 faiss/torch/BGE 等重依赖即可运行。
通过覆盖 engine._client 注入 FakeHttpClient，模拟 LLM 流式/异常；
通过 FakeRetriever 注入预设检索结果。
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

# 将项目根目录加入 sys.path，保证 from qa import QAEngine 可用
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def make_doc(
    chunk_id: str,
    chunk_type: str = "child",
    parent_id: str = "parent_0",
    page_content: str = "子块内容",
    parent_content: Optional[str] = "父块完整内容",
    score: float = 0.8,
    source: str = "demo.pdf",
    source_type: str = "text",
) -> Dict[str, Any]:
    """构造一条模拟检索结果（对齐 Retriever.retrieve 返回结构）"""
    result: Dict[str, Any] = {
        "score": score,
        "bm25_score": score * 0.5,
        "vector_score": score * 0.9,
        "page_content": page_content,
        "metadata": {
            "chunk_type": chunk_type,
            "chunk_id": chunk_id,
            "parent_id": parent_id if chunk_type == "child" else None,
            "source": source,
            "source_type": source_type,
        },
        "index": 0,
    }
    if chunk_type == "child" and parent_content is not None:
        result["parent_content"] = parent_content
        result["parent_metadata"] = {"chunk_id": parent_id}
    return result


class FakeRetriever:
    """模拟 retrieve.Retriever

    通过 results 列表预设检索返回，支持抛异常模拟检索失败。
    """

    def __init__(
        self,
        results: Optional[List[Dict[str, Any]]] = None,
        raise_exc: Optional[Exception] = None,
    ):
        self._results = results or []
        self._raise = raise_exc
        self.last_query: Optional[str] = None
        self.last_top_k: Optional[int] = None

    def retrieve(self, query: str, top_k: Optional[int] = None):
        self.last_query = query
        self.last_top_k = top_k
        if self._raise:
            raise self._raise
        return [dict(r) for r in self._results]


def sse_lines(chunks: List[str]) -> List[str]:
    """构造 LLM 流式 SSE data 行（OpenAI 兼容 delta.content）"""
    lines = []
    for c in chunks:
        lines.append("data: " + json.dumps({"choices": [{"delta": {"content": c}}]}))
    lines.append("data: [DONE]")
    return lines


class FakeResponse:
    """模拟 httpx 流式响应"""

    def __init__(self, lines: Optional[List[str]] = None, status_error=None):
        self._lines = lines or []
        self._status_error = status_error

    def raise_for_status(self):
        if self._status_error:
            raise self._status_error

    def iter_lines(self):
        for ln in self._lines:
            yield ln


class _FakeStreamCM:
    def __init__(self, response: FakeResponse):
        self._response = response

    def __enter__(self):
        return self._response

    def __exit__(self, *args):
        return False


class FakeHttpClient:
    """模拟 httpx.Client，控制 stream() 行为

    模式:
        - 正常流式: response=FakeResponse(sse_lines([...]))
        - 网络异常: stream_raises=httpx.RequestError(...)
        - HTTP状态异常: response=FakeResponse(status_error=httpx.HTTPStatusError(...))
    """

    def __init__(
        self,
        response: Optional[FakeResponse] = None,
        stream_raises: Optional[Exception] = None,
        timeout=None,
    ):
        self._response = response
        self._stream_raises = stream_raises

    def stream(self, method: str, url: str, headers=None, json=None):
        if self._stream_raises:
            raise self._stream_raises
        return _FakeStreamCM(self._response)

    def close(self):
        pass


def make_engine(retriever: Any, http_client: FakeHttpClient, api_key: str = "test-key"):
    """构造真实 QAEngine，注入 FakeRetriever 与 FakeHttpClient

    QAEngine.__init__ 从 config 读 LLM 配置并创建 httpx.Client，
    随后用 FakeHttpClient 覆盖 self._client，实现无网络测试。
    api_key 默认设置，以越过 answer() 的 API Key 空值检查（空 query 场景除外）。
    """
    from qa import QAEngine

    engine = QAEngine(retriever)
    engine._client = http_client
    engine.api_key = api_key
    return engine


def request_for_error(method: str = "POST", url: str = "http://test") -> httpx.Request:
    """构造 httpx.Request，用于构建异常对象"""
    return httpx.Request(method, url)
