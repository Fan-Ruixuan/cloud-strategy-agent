"""FAISS 向量库管理模块

全局文件互斥锁保护 add_documents、clear、save、load 操作，
防止多线程读写损坏索引文件。向量维度硬绑定 768，前置维度校验，
与 embedding 输出对齐。文档元数据完整持久化，和 text_chunk 定义的
父子块元数据结构保持一致。

复用基准工程 FAISS-CPU 核心逻辑（禁止重构）:
    1. IndexFlatIP 索引构建（L2 归一化向量内积检索等价余弦相似度）；
    2. faiss.write_index / faiss.read_index 持久化读写；
    3. index.add 批量写入、index.search 向量检索。

兼容性适配:
    - 文件路径、锁超时、保存间隔全部从 config 读取，禁止硬编码；
    - 新增全局文件互斥锁，保护并发读写操作；
    - 向量维度前置校验，768 维硬绑定；
    - 元数据 JSON 持久化，完整保存 text_chunk 父子块元数据结构。

历史避坑:
    - 向量库并发缺陷：clear + add_documents 必须原子化，互斥锁保护；
    - 向量维度不匹配：入库前前置维度校验，768 维硬绑定；
    - 元数据丢失：JSON 持久化完整保存，防止检索溯源断链。
"""

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import faiss
import numpy as np

from config import settings
from text_chunk import Document

logger = logging.getLogger(__name__)


# ───────────────────── 跨平台文件互斥锁 ─────────────────────


class FileMutex:
    """全局文件互斥锁

    使用 threading.Lock + 文件创建锁(O_CREAT|O_EXCL)双重保护:
        1. threading.Lock: 进程内线程并发保护（主防线）
        2. 文件创建锁: 跨进程并发保护（副防线）

    超时机制: 超过 lock_timeout 秒未获取锁则抛出 TimeoutError。
    陈旧锁清理: 锁文件存活时间超过 2 倍超时阈值时判定为残留锁，自动清除。

    历史避坑:
        - 向量库并发缺陷：kb_build 后台任务 clear + add_documents
          必须增加互斥锁，保证操作原子性。
    """

    def __init__(self, lock_file_path: str, timeout: int = 30):
        """初始化文件互斥锁

        Args:
            lock_file_path: 锁文件路径
            timeout: 锁等待超时时间（秒）
        """
        self.lock_file_path = str(lock_file_path)
        self.timeout = timeout
        self._thread_lock = threading.Lock()
        self._locked = False
        self._lock_fd = None

    def acquire(self) -> None:
        """获取文件锁（阻塞等待，超时抛出 TimeoutError）

        先获取线程锁，再获取文件锁。文件锁使用 os.O_CREAT | os.O_EXCL
        原子创建，若文件已存在则等待重试。陈旧锁自动清理。
        """
        # ── 第一防线：线程锁 ──
        if not self._thread_lock.acquire(timeout=self.timeout):
            logger.error("线程锁等待超时 (%ds)", self.timeout)
            raise TimeoutError(f"线程锁等待超时: {self.lock_file_path}")

        # ── 第二防线：进程文件锁 ──
        deadline = time.time() + self.timeout
        while True:
            try:
                # 确保锁文件目录存在
                lock_dir = os.path.dirname(self.lock_file_path)
                if lock_dir:
                    os.makedirs(lock_dir, exist_ok=True)

                # 原子创建锁文件（不存在则创建，已存在则报 FileExistsError）
                self._lock_fd = os.open(
                    self.lock_file_path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                )
                # 写入进程信息便于调试
                os.write(
                    self._lock_fd,
                    f"PID:{os.getpid()}|TID:{threading.get_ident()}".encode(),
                )
                self._locked = True
                return
            except FileExistsError:
                # 锁文件已存在，检查是否为陈旧锁
                try:
                    file_age = time.time() - os.path.getmtime(self.lock_file_path)
                    if file_age > self.timeout * 2:
                        logger.warning(
                            "检测到陈旧锁文件 (%.1fs)，自动清除: %s",
                            file_age,
                            self.lock_file_path,
                        )
                        os.unlink(self.lock_file_path)
                        continue
                except OSError:
                    pass

                if time.time() > deadline:
                    self._thread_lock.release()
                    logger.error(
                        "文件锁等待超时 (%ds): %s",
                        self.timeout,
                        self.lock_file_path,
                    )
                    raise TimeoutError(f"文件锁等待超时: {self.lock_file_path}")
                time.sleep(0.1)

    def release(self) -> None:
        """释放文件锁（先释放文件锁，再释放线程锁）"""
        if self._locked:
            try:
                if self._lock_fd is not None:
                    os.close(self._lock_fd)
                    self._lock_fd = None
                if os.path.exists(self.lock_file_path):
                    os.unlink(self.lock_file_path)
            except OSError as e:
                logger.warning("释放文件锁异常: %s", e)
            finally:
                self._locked = False

        try:
            self._thread_lock.release()
        except RuntimeError:
            pass

    def __enter__(self) -> "FileMutex":
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        self.release()
        return False


# ───────────────────── FAISS 向量库管理器 ─────────────────────


class FAISSStore:
    """FAISS 向量库管理器

    全局文件互斥锁保护并发读写，向量维度硬绑定 768，
    文档元数据 JSON 持久化，和 text_chunk 父子块元数据结构一致。

    复用基准工程 FAISS-CPU 核心逻辑（禁止重构）:
        - IndexFlatIP 索引构建（L2 归一化向量内积 = 余弦相似度）；
        - faiss.write_index / faiss.read_index 持久化读写；
        - index.add 批量写入、index.search 向量检索。

    对外接口:
        add_documents(embeddings, documents)  — 批量入库向量 + 元数据
        rebuild(embeddings, documents)        — 原子化重建（clear + add + save）
        search(query_vector, top_k)           — 向量检索，返回得分 + 文档元数据
        clear()                                — 清空索引和元数据
        save()                                 — 持久化到磁盘
        load()                                 — 从磁盘加载
        get_document(index)                   — 按索引获取文档元数据
        get_document_by_chunk_id(chunk_id)     — 按 chunk_id 查找文档

    管线衔接:
        上游: embedding.EmbeddingManager.embed_documents() → (embeddings, documents)
        下游: retrieve.Retriever 向量检索召回
    """

    # 向量维度硬绑定 768（BGE-base-zh 输出维度，禁止修改）
    DIMENSION = 768

    def __init__(self):
        """初始化 FAISS 向量库管理器

        从 config 读取索引路径、锁超时、保存间隔等全部参数。
        尝试加载已有索引，不存在则创建空索引。
        """
        self.index_path = Path(settings.faiss.index_path)
        self.dimension = self.DIMENSION  # 硬绑定 768，与 embedding 对齐
        self.lock_timeout = settings.faiss.lock_timeout
        self.save_interval = settings.faiss.save_interval

        # 派生文件路径（索引路径无扩展名，按需追加后缀）
        path_prefix = str(self.index_path)
        self.index_file = Path(path_prefix + ".index")
        self.meta_file = Path(path_prefix + ".meta.json")
        self.lock_file = Path(path_prefix + ".lock")

        # 全局文件互斥锁
        self._mutex = FileMutex(str(self.lock_file), self.lock_timeout)

        # 索引与元数据状态
        self.index = None  # faiss.IndexFlatIP 实例
        self.documents: List[Dict[str, Any]] = []
        self._unsaved_count = 0

        # 尝试加载已有索引
        self.load()

        logger.info(
            "FAISSStore 初始化完成 | 维度: %d | 路径: %s | 锁超时: %ds | 保存间隔: %d",
            self.dimension,
            self.index_file,
            self.lock_timeout,
            self.save_interval,
        )

    # ───────────────── 内部方法（调用方需持锁）─────────────────

    def _create_index(self) -> None:
        """创建空 FAISS 索引（IndexFlatIP，内积检索）

        L2 归一化向量的内积等价于余弦相似度，IndexFlatIP 精确检索。
        """
        self.index = faiss.IndexFlatIP(self.dimension)

    def _validate_dimension(self, embeddings: List[np.ndarray]) -> None:
        """向量维度前置校验

        Args:
            embeddings: 向量数组列表

        Raises:
            ValueError: 向量维度与 768 不匹配
        """
        if not embeddings:
            return

        actual_dim = embeddings[0].shape[0]
        if actual_dim != self.dimension:
            logger.error(
                "向量维度不匹配: 期望 %d, 实际 %d",
                self.dimension,
                actual_dim,
            )
            raise ValueError(
                f"向量维度不匹配: 期望 {self.dimension}, 实际 {actual_dim}"
            )

    def _add_documents_locked(
        self,
        embeddings: List[np.ndarray],
        documents: List[Document],
    ) -> None:
        """批量入库向量与元数据（无锁内部方法）

        核心逻辑（禁止重构）:
            1. 向量转 float32 + np.array；
            2. index.add 批量写入；
            3. 元数据同步追加到 documents 列表；
            4. 达到 save_interval 自动持久化。

        Args:
            embeddings: 向量数组列表（768 维，与 documents 一一对应）
            documents: Document 对象列表（来自 text_chunk 输出）
        """
        if not embeddings or not documents:
            logger.warning("入库跳过：embeddings 或 documents 为空")
            return

        if len(embeddings) != len(documents):
            logger.error(
                "入库数量不一致: embeddings=%d, documents=%d",
                len(embeddings),
                len(documents),
            )
            raise ValueError(
                f"入库数量不一致: embeddings={len(embeddings)}, "
                f"documents={len(documents)}"
            )

        # 前置维度校验
        self._validate_dimension(embeddings)

        # 确保索引已初始化
        if self.index is None:
            self._create_index()

        # ── 向量写入（FAISS 核心逻辑，禁止重构）──
        vectors = np.array(embeddings).astype("float32")
        self.index.add(vectors)

        # ── 元数据同步持久化（与 text_chunk 父子块结构一致）──
        for doc in documents:
            self.documents.append(
                {
                    "page_content": doc.page_content,
                    "metadata": doc.metadata,
                }
            )

        self._unsaved_count += len(documents)

        # 达到保存间隔自动持久化
        if self.save_interval > 0 and self._unsaved_count >= self.save_interval:
            self._save_locked()
            self._unsaved_count = 0

        logger.info(
            "入库完成 | 新增: %d | 总计: %d",
            len(embeddings),
            self.index.ntotal,
        )

    def _save_locked(self) -> None:
        """持久化索引和元数据到磁盘（无锁内部方法）

        FAISS 索引使用 faiss.write_index 二进制写入；
        文档元数据使用 JSON 格式写入，完整保存父子块元数据结构。
        """
        if self.index is None:
            return

        # 确保目录存在
        self.index_file.parent.mkdir(parents=True, exist_ok=True)

        # ── FAISS 索引持久化（核心逻辑，禁止重构）──
        faiss.write_index(self.index, str(self.index_file))

        # ── 文档元数据持久化（JSON 格式，完整保存父子块结构）──
        with open(self.meta_file, "w", encoding="utf-8") as f:
            json.dump(self.documents, f, ensure_ascii=False, indent=2)

        logger.debug("索引持久化完成 | 向量数: %d", self.index.ntotal)

    def _load_locked(self) -> None:
        """从磁盘加载索引和元数据（无锁内部方法）

        FAISS 索引使用 faiss.read_index 二进制读取；
        文档元数据从 JSON 文件加载。

        文件不存在时创建空索引。
        """
        if self.index_file.exists() and self.meta_file.exists():
            try:
                # ── FAISS 索引加载（核心逻辑，禁止重构）──
                self.index = faiss.read_index(str(self.index_file))

                # ── 文档元数据加载 ──
                with open(self.meta_file, "r", encoding="utf-8") as f:
                    self.documents = json.load(f)

                logger.info(
                    "索引加载完成 | 向量数: %d | 文档数: %d",
                    self.index.ntotal,
                    len(self.documents),
                )
            except Exception as e:
                logger.error("索引加载失败，创建空索引: %s", e)
                self._create_index()
                self.documents = []
        else:
            # 索引文件不存在，创建空索引
            self._create_index()
            self.documents = []
            logger.info("索引文件不存在，创建空索引")

    def _clear_locked(self) -> None:
        """清空索引和元数据（无锁内部方法）"""
        self._create_index()
        self.documents = []
        self._unsaved_count = 0
        logger.info("索引已清空")

    # ───────────────── 对外公开方法（全部加锁）─────────────────

    def add_documents(
        self,
        embeddings: List[np.ndarray],
        documents: List[Document],
    ) -> None:
        """批量入库向量与文档元数据

        管线衔接:
            上游: embedding.EmbeddingManager.embed_documents() → (embeddings, documents)
            下游: retrieve.Retriever 向量检索召回

        并发保护: 全局文件互斥锁，防止多线程写入损坏索引。
        维度校验: 入库前校验向量维度为 768，不匹配抛出 ValueError。
        自动持久化: 达到 save_interval 自动保存到磁盘。

        Args:
            embeddings: 向量数组列表（768 维，与 documents 一一对应）
            documents: Document 对象列表（来自 text_chunk 输出）
        """
        with self._mutex:
            self._add_documents_locked(embeddings, documents)

    def rebuild(
        self,
        embeddings: List[np.ndarray],
        documents: List[Document],
    ) -> None:
        """原子化重建索引（clear + add_documents + save）

        历史避坑:
            向量库并发缺陷——kb_build 后台任务 clear 与 add_documents
            必须原子化，互斥锁保护，防止重建过程中检索到半残索引。

        Args:
            embeddings: 向量数组列表（768 维）
            documents: Document 对象列表
        """
        with self._mutex:
            self._clear_locked()
            self._add_documents_locked(embeddings, documents)
            self._save_locked()
            self._unsaved_count = 0

        logger.info("索引原子化重建完成 | 总向量数: %d", self.index.ntotal)

    def search(
        self,
        query_vector: np.ndarray,
        top_k: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """向量检索

        管线衔接:
            上游: retrieve.Retriever 混合检索模块
            下游: 返回得分 + 文档元数据，供检索排序和 LLM 上下文构建

        并发保护: 全局文件互斥锁，防止读时写入冲突。
        BGE 向量已 L2 归一化，IndexFlatIP 内积 = 余弦相似度。

        Args:
            query_vector: 查询向量（768 维）
            top_k: 返回结果数，None 时从 config 读取

        Returns:
            检索结果列表，每项包含:
                - score: 相似度得分（float）
                - page_content: 文本内容（str）
                - metadata: 完整元数据（dict，含父子块 ID）
                - index: FAISS 索引位置（int）
        """
        with self._mutex:
            if self.index is None or self.index.ntotal == 0:
                return []

            top_k = top_k or settings.retrieval.top_k
            top_k = min(top_k, self.index.ntotal)

            # 查询向量维度校验
            query_dim = np.asarray(query_vector).shape[0]
            if query_dim != self.dimension:
                raise ValueError(
                    f"查询向量维度不匹配: 期望 {self.dimension}, "
                    f"实际 {query_dim}"
                )

            # ── 向量检索（FAISS 核心逻辑，禁止重构）──
            query = np.array([query_vector]).astype("float32")
            scores, indices = self.index.search(query, top_k)

            # ── 组装检索结果（在锁内完成，防止元数据竞争）──
            results: List[Dict[str, Any]] = []
            for score, idx in zip(scores[0], indices[0]):
                if idx >= 0 and idx < len(self.documents):
                    doc = self.documents[idx]
                    results.append(
                        {
                            "score": float(score),
                            "page_content": doc["page_content"],
                            "metadata": doc["metadata"],
                            "index": int(idx),
                        }
                    )

        logger.debug("向量检索完成 | top_k=%d | 命中: %d", top_k, len(results))
        return results

    def clear(self) -> None:
        """清空索引和元数据

        并发保护: 全局文件互斥锁，防止清空时并发写入。
        清空后自动持久化空索引到磁盘。
        """
        with self._mutex:
            self._clear_locked()
            self._save_locked()
            self._unsaved_count = 0

    def save(self) -> None:
        """持久化索引和元数据到磁盘

        并发保护: 全局文件互斥锁，防止写入时并发读取。
        """
        with self._mutex:
            self._save_locked()
            self._unsaved_count = 0

    def load(self) -> None:
        """从磁盘加载索引和元数据

        并发保护: 全局文件互斥锁，防止加载时并发写入。
        文件不存在时创建空索引。
        """
        with self._mutex:
            self._load_locked()

    def get_document(self, index: int) -> Optional[Dict[str, Any]]:
        """按索引获取文档元数据

        用于 retrieve 模块按 parent_id 查找父块内容时使用。

        Args:
            index: FAISS 索引位置

        Returns:
            文档字典（page_content + metadata），索引越界返回 None
        """
        with self._mutex:
            if 0 <= index < len(self.documents):
                return self.documents[index]
            return None

    def get_document_by_chunk_id(self, chunk_id: str) -> Optional[Dict[str, Any]]:
        """按 chunk_id 查找文档元数据

        用于 retrieve 模块检索后按 parent_id 向上扩展父块内容。

        Args:
            chunk_id: 块标识（如 "parent_0", "child_0_1"）

        Returns:
            文档字典（page_content + metadata），未找到返回 None
        """
        with self._mutex:
            for doc in self.documents:
                if doc["metadata"].get("chunk_id") == chunk_id:
                    return doc
            return None

    @property
    def total(self) -> int:
        """当前索引中的向量总数"""
        with self._mutex:
            return self.index.ntotal if self.index else 0

    def __len__(self) -> int:
        return self.total
