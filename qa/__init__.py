"""qa LLM 问答引擎模块包

强约束 Prompt + 混合检索上下文 + LLM 流式生成。
是 retrieve 混合检索与 api 前后端交互之间的问答桥梁。

模块组成:
    - QAEngine: LLM 流式问答 + SSE 事件输出 + 溯源引用
"""

from qa.qa_engine import QAEngine

__all__ = ["QAEngine"]
