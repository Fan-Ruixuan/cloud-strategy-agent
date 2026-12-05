"""问答路由：SSE 流式接口 + 同步调试接口

严格封装 qa.QAEngine：
    - POST /api/qa/stream  → SSE 流式，调用 QAEngine.answer()
    - POST /api/qa/sync    → 同步调试，调用 QAEngine.answer_sync()

硬性约束:
    1. 仅调用 answer() / answer_sync()，严禁使用过时方法 generate_answer_stream()；
    2. SSE 事件类型严格对齐 qa_engine 输出：retrieval / thinking / content / done / error，
       本层不增删、不改写事件类型，仅做 event/data → SSE 协议格式转换；
    3. answer()/answer_sync() 为同步阻塞调用，必须经 threadpool 包裹，避免阻塞事件循环。
"""

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool

from api.deps import get_qa_engine
from api.schemas import QueryRequest, SyncQAResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["qa"])


@router.post("/api/qa/stream")
async def stream_qa(
    req: QueryRequest,
    engine: Any = Depends(get_qa_engine),
) -> EventSourceResponse:
    """SSE 流式问答接口

    封装 QAEngine.answer()，将其 yield 的 {"event", "data"} 事件字典
    转换为标准 SSE 响应（event: <type>\\ndata: <json>）。

    事件类型（与 qa_engine 完全一致，禁止修改）:
        - retrieval: 检索召回参考文档
        - thinking:  检索完成，正在生成
        - content:   LLM 生成文本分片
        - done:      生成结束，携带完整引用
        - error:     异常信息（空 query / 检索空 / LLM 调用失败等）

    线程安全:
        answer() 内部含 httpx 阻塞流式读取 + torch 检索，经 iterate_in_threadpool
        在线程池执行，每个 yield 之间释放事件循环，不阻塞其他请求。
    """

    async def event_generator():
        # answer() 是同步生成器，在线程池中迭代，避免阻塞事件循环
        sync_gen = engine.answer(req.query, req.top_k)
        try:
            async for evt in iterate_in_threadpool(sync_gen):
                # evt = {"event": str, "data": dict}
                # SSE data 字段必须是字符串，将 data 字典序列化为 JSON
                yield {
                    "event": evt["event"],
                    "data": json.dumps(evt["data"], ensure_ascii=False),
                }
        except Exception as e:
            # 兜底：QAEngine 内部已捕获绝大多数异常并产出 error 事件，
            # 此处仅防御 iterate_in_threadpool 基础设施异常
            logger.error("SSE 流生成异常: %s", e)
            yield {
                "event": "error",
                "data": json.dumps(
                    {"message": f"SSE 流生成异常: {e}"}, ensure_ascii=False
                ),
            }

    return EventSourceResponse(event_generator())


@router.post("/api/qa/sync", response_model=SyncQAResponse)
async def sync_qa(
    req: QueryRequest,
    engine: Any = Depends(get_qa_engine),
) -> SyncQAResponse:
    """同步调试接口

    封装 QAEngine.answer_sync()，返回完整结构化结果，用于非 SSE 场景调试。
    answer_sync() 内部收集 answer() 全部事件，返回 {answer, references, error, finished}。
    """
    result = await run_in_threadpool(engine.answer_sync, req.query, req.top_k)
    return SyncQAResponse(**result)
