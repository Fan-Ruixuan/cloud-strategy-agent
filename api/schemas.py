"""请求/响应数据模型

严格对齐 qa.QAEngine.answer_sync() 返回结构与 answer() 的 SSE 事件 data 载荷，
禁止私自新增字段或修改结构（前端 TS 类型已固定）。
"""

from typing import List, Optional

from pydantic import BaseModel


class QueryRequest(BaseModel):
    """问答请求（SSE 流式 / 同步调试共用）

    Attributes:
        query: 用户查询文本（空值交由 QAEngine 兜底为 error 事件，不在模型层拦截，
               以保证「空query」场景可测）
        top_k: 检索返回数，None 时由 QAEngine 从 config 读取
    """

    query: str
    top_k: Optional[int] = None


class Reference(BaseModel):
    """溯源引用（对齐 QAEngine._build_references 输出字段）"""

    chunk_id: str = ""
    source: str = ""
    source_type: str = ""
    chunk_type: str = ""
    score: float = 0.0
    page_content: str = ""


class SyncQAResponse(BaseModel):
    """同步问答响应（对齐 QAEngine.answer_sync() 返回结构）

    Attributes:
        answer: 完整回答文本
        references: 溯源引用列表
        error: 错误信息（无错误为 None）
        finished: 是否正常执行至 done 事件
    """

    answer: str
    references: List[Reference] = []
    error: Optional[str] = None
    finished: bool = False
