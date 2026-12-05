"""RAG 全链路单例依赖注入

首次 QA 请求时构建 FAISSStore → EmbeddingManager → Retriever → QAEngine 全链路，
双检锁保证单例。重依赖延迟到函数内导入，确保 /api/health 在依赖未安装时仍可响应。

历史避坑:
    - EmbeddingManager.__init__ 会加载 BGE 模型（重开销），禁止在应用启动阶段构建；
    - QAEngine 线程不安全：单例化后通过 update_config 热更新，避免运行时换实例。
"""

import logging
import threading
from typing import TYPE_CHECKING, Any

logger = logging.getLogger(__name__)

if TYPE_CHECKING:  # 仅类型检查期导入，运行期延迟导入
    from knowledge import KBStateStore, KnowledgeBuilder
    from qa import QAEngine

# 单例 + 双检锁
_qa_engine: Any = None
_lock = threading.Lock()


def get_qa_engine() -> "QAEngine":
    """获取 QAEngine 单例（首次调用构建全链路）

    管线衔接:
        FAISSStore → EmbeddingManager → Retriever(retriever) → QAEngine(retriever)

    Returns:
        QAEngine 实例（全局单例）

    Raises:
        构建过程中的异常向上抛出（如嵌入模型加载失败），单例保持 None 以便下次重试。
    """
    global _qa_engine
    if _qa_engine is None:
        with _lock:
            if _qa_engine is None:
                # 延迟导入重依赖，保证 /api/health 等轻量接口不受影响
                from embedding import EmbeddingManager
                from qa import QAEngine
                from retrieve import Retriever
                from vector_store import FAISSStore

                logger.info("开始构建 RAG 全链路单例...")
                faiss_store = FAISSStore()
                embedding_manager = EmbeddingManager()
                retriever = Retriever(faiss_store, embedding_manager)
                _qa_engine = QAEngine(retriever)
                logger.info("RAG 全链路单例构建完成")
    return _qa_engine


# ───────────────────── 知识库管理单例 ─────────────────────
# 与 QAEngine 共享同一份 FAISS / Embedding / Retriever 实例，
# 保证「构建写入」与「问答检索」操作的是同一个向量库。

_state_store: Any = None
_knowledge_builder: Any = None
_builder_lock = threading.Lock()


def get_state_store() -> "KBStateStore":
    """状态存储器单例（knowledge_state.json 单一事实源）"""
    global _state_store
    if _state_store is None:
        with _builder_lock:
            if _state_store is None:
                from knowledge import KBStateStore

                _state_store = KBStateStore()
    return _state_store


def get_knowledge_builder() -> "KnowledgeBuilder":
    """知识库构建器单例，复用 QA 的 RAG 底层实例（同一 FAISS/Embedding/Retriever）。"""
    global _knowledge_builder
    if _knowledge_builder is None:
        with _builder_lock:
            if _knowledge_builder is None:
                from knowledge import KnowledgeBuilder

                qa_engine = get_qa_engine()                 # 复用 RAG 单例
                _knowledge_builder = KnowledgeBuilder(
                    state_store=get_state_store(),
                    faiss_store=qa_engine.retriever.faiss_store,
                    embedding_manager=qa_engine.retriever.embedding_manager,
                    retriever=qa_engine.retriever,
                )
    return _knowledge_builder
