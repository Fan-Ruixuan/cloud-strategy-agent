"""QA 问答引擎模块

强约束 Prompt + 混合检索上下文 + LLM 流式生成。
仅依据检索内容作答，禁止 LLM 编造内容，无检索素材如实告知。

复用基准工程核心生成链路（禁止重构）:
    1. 检索结果上下文拼装（page_content / parent_content → 上下文文本）；
    2. 强约束 Prompt 模板（system + user 消息构造）；
    3. OpenAI 兼容流式 API 调用（SSE chunk 解析）。

兼容性适配:
    - LLM 模型地址、超时、上下文最大长度、Prompt 模板名称、温度参数全部从 config 读取；
    - 依赖注入 Retriever 实例，先检索后生成；
    - 流式输出兼容 SSE 协议，输出结构预留溯源引用（携带 chunk_id）；
    - 完整捕获 LLM 调用异常、检索空结果兜底逻辑。

历史避坑:
    - LLM 幻觉：强约束 Prompt，无检索素材如实告知；
    - OpenAI SDK 代理报错：使用独立 httpx.Client 注入，不传递 proxies 参数；
    - 千帆 API 报错：模型名称严格匹配、base_url 末尾必须携带斜杠；
    - QAEngine 线程不安全：运行时切换配置增加线程锁保护。
"""

import json
import logging
import threading
from typing import Any, Dict, Generator, List, Optional

import httpx

from config import settings

logger = logging.getLogger(__name__)

# 常量定义
CHAR_PER_TOKEN_ESTIMATE = 2  # 中文粗略换算常量
MAX_ALLOWED_TOP_K = 20       # 检索最大条数硬上限，防御超大top_k
CONTEXT_SAFE_MARGIN_TOKENS = 512  # 预留模型输出token空间


# ───────────────────── Prompt 模板定义 ─────────────────────

PROMPT_TEMPLATES: Dict[str, Dict[str, str]] = {
    "strict_rag": {
        "system": (
            "你是一个专业的运营策略分析助手。"
            "请严格依据以下检索资料回答用户问题，禁止编造内容。"
            "如果检索资料中不包含相关信息，请如实告知用户未找到相关内容。"
            "回答时请标注引用来源（如 [chunk_id]）。"
        ),
        "user_template": (
            "检索资料：\n{context}\n\n"
            "用户问题：{query}\n\n"
            "请基于上述检索资料回答："
        ),
    },
}


# ───────────────────── QA 问答引擎 ─────────────────────

class QAEngine:
    """LLM 问答引擎

    强约束 Prompt + 混合检索上下文 + LLM 流式生成。
    依赖注入 Retriever 实例，先执行混合检索再组装上下文送入大模型。

    依赖（依赖注入）:
        retriever: retrieve.Retriever 实例（混合检索 + 父块扩展）

    对外接口:
        answer(query, top_k)       — 流式问答入口（generator，兼容 SSE）
        answer_sync(query, top_k)   — 同步问答（返回完整结构化结果）
        update_config(**kwargs)     — 运行时线程安全切换 LLM 配置
        close()                     — 关闭 HTTP 客户端

    SSE 事件类型:
        thinking  — 检索完成，正在生成
        retrieval — 检索召回的参考文档（携带 chunk_id 溯源）
        content   — LLM 生成的文本分片
        done      — 生成结束，携带完整引用
        error     — 异常信息（检索空结果或 LLM 调用失败）

    管线衔接:
        上游: Retriever.retrieve → 混合检索结果 + 父块扩展
        下游: SSE 事件流 → api 层 → 前端 useSSE Hook 渲染
    """

    def __init__(self, retriever: Any):
        """初始化 QA 问答引擎

        从 config 读取 LLM 参数，创建独立 httpx.Client（不传递 proxies 参数）。

        Args:
            retriever: retrieve.Retriever 实例（混合检索）
        """
        self.retriever = retriever

        # 从 config 读取 LLM 参数（禁止硬编码）
        self.api_key = settings.llm.api_key
        self.base_url = settings.llm.base_url
        self.model_name = settings.llm.model_name
        self.timeout = settings.llm.timeout
        self.max_tokens = settings.llm.max_tokens
        self.temperature = settings.llm.temperature
        self.max_context_tokens = settings.context.max_context_tokens
        self.prompt_template = settings.llm.prompt_template

        # base_url 末尾必须携带斜杠（千帆兼容接口要求）
        if not self.base_url.endswith("/"):
            self.base_url += "/"
            logger.warning("base_url 末尾未携带斜杠，已自动补充")

        # 线程安全锁（保护运行时配置切换）
        self._lock = threading.Lock()

        # 独立 httpx.Client（不传递 proxies 参数，避免代理报错）
        self._client = httpx.Client(timeout=self.timeout)

        # 加载 Prompt 模板
        self._prompt = PROMPT_TEMPLATES.get(
            self.prompt_template, PROMPT_TEMPLATES["strict_rag"]
        )

        logger.info(
            "QAEngine 初始化完成 | 模型: %s | base_url: %s | "
            "温度: %.1f | max_tokens: %d | 模板: %s",
            self.model_name,
            self.base_url,
            self.temperature,
            self.max_tokens,
            self.prompt_template,
        )

    # ───────────────── 内部方法 ─────────────────

    def _deduplicate_retrieve_results(self, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """根据chunk_id对检索结果去重，保留分数更高的条目"""
        seen: Dict[str, Dict[str, Any]] = {}
        for item in results:
            cid = item["metadata"].get("chunk_id", "")
            if not cid:
                continue
            if cid not in seen or item["score"] > seen[cid]["score"]:
                seen[cid] = item
        deduped = list(seen.values())
        # 重新按分数降序
        deduped.sort(key=lambda x: x["score"], reverse=True)
        return deduped

    def _build_context(self, results: List[Dict[str, Any]]) -> str:
        """组装检索上下文

        优先使用父块内容（更完整），子块内容作为补充。
        按得分降序排列，预留输出token余量，控制上下文长度。

        Args:
            results: Retriever.retrieve 返回的检索结果列表

        Returns:
            组装后的上下文文本，每个片段标注 [chunk_id]
        """
        context_parts: List[str] = []
        total_chars = 0
        effective_max_tokens = self.max_context_tokens - CONTEXT_SAFE_MARGIN_TOKENS
        max_chars = effective_max_tokens * CHAR_PER_TOKEN_ESTIMATE

        for r in results:
            # 优先父块内容（更完整上下文），子块内容作为补充
            content = r.get("parent_content") or r["page_content"]
            chunk_id = r["metadata"].get("chunk_id", "")
            seg_text = f"[{chunk_id}] {content}"

            seg_len = len(seg_text)
            if total_chars + seg_len > max_chars:
                remaining = max_chars - total_chars
                if remaining > 120:
                    seg_text = seg_text[:remaining] + "……"
                    context_parts.append(seg_text)
                break

            context_parts.append(seg_text)
            total_chars += seg_len

        return "\n\n".join(context_parts) if context_parts else ""

    def _build_messages(
        self, query: str, context: str
    ) -> List[Dict[str, str]]:
        """构建 LLM 消息（system + user）

        Args:
            query: 用户查询文本
            context: 组装后的检索上下文

        Returns:
            OpenAI 兼容消息列表 [{role, content}, ...]
        """
        system_prompt = self._prompt["system"]
        user_content = self._prompt["user_template"].format(
            context=context,
            query=query,
        )
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

    def _call_llm_stream(
        self, messages: List[Dict[str, str]]
    ) -> Generator[str, None, None]:
        """调用 LLM 流式 API（OpenAI 兼容 SSE 格式）

        核心生成链路（禁止重构）:
            1. 构造请求 headers + payload；
            2. httpx.Client.stream 发起流式 POST 请求；
            3. 解析 SSE data 行，提取 delta.content 文本分片。

        Args:
            messages: LLM 消息列表

        Yields:
            LLM 生成的文本分片
        """
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model_name,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "stream": True,
        }

        # base_url 末尾已携带斜杠，直接拼接端点
        url = f"{self.base_url}chat/completions"

        with self._client.stream(
            "POST", url, headers=headers, json=payload
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                if not line.startswith("data:"):
                    continue

                data = line[5:].strip()
                if data == "[DONE]":
                    return

                try:
                    chunk = json.loads(data)
                    choices = chunk.get("choices", [])
                    if choices:
                        delta = choices[0].get("delta", {})
                        content = delta.get("content", "")
                        if content:
                            yield content
                except json.JSONDecodeError:
                    continue

    def _build_references(
        self, results: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """构建溯源引用列表（携带 chunk_id）

        Args:
            results: Retriever.retrieve 返回的检索结果列表

        Returns:
            溯源引用列表，每项包含 chunk_id / source / score 等元数据
        """
        references: List[Dict[str, Any]] = []
        for r in results:
            references.append(
                {
                    "chunk_id": r["metadata"].get("chunk_id", ""),
                    "source": r["metadata"].get("source", ""),
                    "source_type": r["metadata"].get("source_type", ""),
                    "chunk_type": r["metadata"].get("chunk_type", ""),
                    "score": r["score"],
                    "page_content": r["page_content"][:200],
                }
            )
        return references

    # ───────────────── 对外公开方法 ─────────────────

    def answer(
        self,
        query: str,
        top_k: Optional[int] = None,
    ) -> Generator[Dict[str, Any], None, None]:
        """流式问答入口（generator，兼容 SSE 协议）

        管线衔接:
            上游: 用户 query → Retriever.retrieve 混合检索
            下游: SSE 事件流 → api 层 → 前端 useSSE Hook 渲染

        核心流程:
            1. 参数校验、API Key 配置检查；
            2. 混合检索 + 结果去重；
            3. 检索空结果兜底；
            4. 发送 retrieval 事件（携带 chunk_id 溯源）；
            5. 组装上下文 + 构建 Prompt；
            6. 发送 thinking 事件；
            7. 调用 LLM 流式生成，逐片推送 content 事件；
            8. 发送 done 事件（携带完整引用）。

        Args:
            query: 用户查询文本
            top_k: 检索返回数，None 时从 config 读取

        Yields:
            SSE 事件字典 {"event": str, "data": dict}
        """
        # ── 1. 参数校验 ──
        query = query.strip()
        if not query:
            yield {
                "event": "error",
                "data": {"message": "查询内容不能为空"},
            }
            return

        # ── API Key 配置检查 ──
        if not self.api_key:
            logger.error("LLM API Key 未配置")
            yield {
                "event": "error",
                "data": {
                    "message": "LLM API Key 未配置，请在 .env 中设置 LLM_API_KEY"
                },
            }
            return

        # 限制top_k上限防御
        if top_k and top_k > MAX_ALLOWED_TOP_K:
            logger.warning(f"top_k {top_k} 超过上限，截断至 {MAX_ALLOWED_TOP_K}")
            top_k = MAX_ALLOWED_TOP_K

        # ── 2. 混合检索 ──
        try:
            raw_results = self.retriever.retrieve(query, top_k)
            results = self._deduplicate_retrieve_results(raw_results)
        except Exception as e:
            logger.error("检索失败: %s", e)
            yield {
                "event": "error",
                "data": {"message": f"检索失败: {e}"},
            }
            return

        # ── 3. 检索空结果兜底 ──
        if not results:
            logger.info("检索结果为空，返回兜底响应")
            yield {
                "event": "error",
                "data": {
                    "message": "未检索到相关内容，无法回答该问题。"
                },
            }
            return

        # ── 4. 发送检索参考事件（携带 chunk_id 溯源）──
        references = self._build_references(results)
        yield {
            "event": "retrieval",
            "data": {"references": references},
        }

        # ── 5. 组装上下文 + 构建 Prompt ──
        context = self._build_context(results)
        messages = self._build_messages(query, context)

        # ── 6. 发送 thinking 事件 ──
        yield {
            "event": "thinking",
            "data": {"message": "正在生成回答..."},
        }

        # ── 7. 调用 LLM 流式生成 ──
        try:
            for chunk_text in self._call_llm_stream(messages):
                yield {
                    "event": "content",
                    "data": {"text": chunk_text},
                }
        except httpx.HTTPStatusError as e:
            logger.error("LLM API HTTP 错误: %s", e)
            yield {
                "event": "error",
                "data": {
                    "message": f"LLM 服务调用失败 (HTTP {e.response.status_code})"
                },
            }
            return
        except httpx.RequestError as e:
            logger.error("LLM API 网络错误: %s", e)
            yield {
                "event": "error",
                "data": {"message": f"LLM 服务连接失败: {e}"},
            }
            return
        except Exception as e:
            logger.error("LLM 调用异常: %s", e)
            yield {
                "event": "error",
                "data": {"message": f"生成回答时发生异常: {e}"},
            }
            return

        # ── 8. 发送 done 事件（携带完整引用）──
        yield {
            "event": "done",
            "data": {"references": references},
        }

    def answer_sync(
        self,
        query: str,
        top_k: Optional[int] = None,
    ) -> Dict[str, Any]:
        """同步问答（返回完整结构化结果）

        收集所有流式事件，返回结构化结果。
        用于非 SSE 场景（如 API 测试、批量处理）。

        Args:
            query: 用户查询文本
            top_k: 检索返回数，None 时从 config 读取

        Returns:
            结构化结果:
                - answer: 完整回答文本（str）
                - references: 溯源引用列表（携带 chunk_id）
                - error: 错误信息（str 或 None）
                - finished: bool 标记是否正常执行至done
        """
        references: List[Dict[str, Any]] = []
        content_parts: List[str] = []
        error_msg: Optional[str] = None
        finished = False

        for event in self.answer(query, top_k):
            event_type = event["event"]
            data = event["data"]

            if event_type == "retrieval":
                references = data.get("references", [])
            elif event_type == "content":
                content_parts.append(data.get("text", ""))
            elif event_type == "error":
                error_msg = data.get("message", "未知错误")
            elif event_type == "done":
                finished = True

        return {
            "answer": "".join(content_parts),
            "references": references,
            "error": error_msg,
            "finished": finished,
        }

    def update_config(self, **kwargs: Any) -> None:
        """运行时线程安全切换 LLM 配置

        历史避坑:
            QAEngine 线程不安全——运行时切换引擎实例增加线程锁保护。

        支持参数:
            api_key, base_url, model_name, temperature, max_tokens,
            timeout, prompt_template
        """
        with self._lock:
            need_rebuild_client = False
            if "api_key" in kwargs:
                self.api_key = kwargs["api_key"]
            if "base_url" in kwargs:
                self.base_url = kwargs["base_url"]
                if not self.base_url.endswith("/"):
                    self.base_url += "/"
                    logger.warning("更新base_url，自动补充末尾斜杠")
            if "model_name" in kwargs:
                self.model_name = kwargs["model_name"]
            if "temperature" in kwargs:
                self.temperature = kwargs["temperature"]
            if "max_tokens" in kwargs:
                self.max_tokens = kwargs["max_tokens"]
            if "timeout" in kwargs:
                self.timeout = kwargs["timeout"]
                need_rebuild_client = True
            if "prompt_template" in kwargs:
                self.prompt_template = kwargs["prompt_template"]
                self._prompt = PROMPT_TEMPLATES.get(
                    self.prompt_template,
                    PROMPT_TEMPLATES["strict_rag"],
                )

            # 超时变更重建http客户端
            if need_rebuild_client:
                self._client.close()
                self._client = httpx.Client(timeout=self.timeout)

            logger.info(
                "QAEngine 配置已更新 | 模型: %s | 温度: %.1f | 模板: %s",
                self.model_name,
                self.temperature,
                self.prompt_template,
            )

    def close(self) -> None:
        """关闭 HTTP 客户端"""
        self._client.close()
        logger.info("QAEngine HTTP 客户端已关闭")

    def __enter__(self) -> "QAEngine":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        self.close()
        return False