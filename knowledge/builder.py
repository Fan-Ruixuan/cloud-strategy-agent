"""知识库构建编排器 KnowledgeBuilder

唯一写入入口（经验 #704548 成功经验 2）:
    所有 新增文件 / 删除文件 / 全量重建 都走此类，避免重复实现漂移。

管线（严格固定，禁止改变执行顺序）:
    解析 TextProcessor / ImageProcessor
       → 分块 ChunkManager.split_text (source_type text/image)
       → 嵌入 EmbeddingManager.embed_documents
       → 入库 FAISSStore (rebuild = 原子 clear+add+save，互斥锁保护)
       → 同步 Retriever.rebuild (从 FAISS 全量重算 BM25)
       → 更新 KBStateStore (单一事实源)

历史避坑:
    - 重型解析器（PaddleOCR/BGE）延迟初始化，import 期无副作用（#1219750 失败经验 2）；
    - build 同步在请求链路内完成，禁止「下次启动再重建」（#704548 失败经验 1）；
    - 顶层异常返回结构化错误，不抛 500（#704548 失败经验 2）。
"""

import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional, Tuple

from config import settings
from knowledge.models import (
    BuildPhase,
    BuildResponse,
    FileRecord,
    FileStatus,
)
from knowledge.state_store import KBStateStore

logger = logging.getLogger(__name__)


class KnowledgeBuilder:
    """知识库构建、文件管理、原子重建编排器"""

    def __init__(
        self,
        state_store: KBStateStore,
        faiss_store: Any,
        embedding_manager: Any,
        retriever: Any,
    ):
        self._lock = threading.Lock()           # 序列化 build / delete 写操作
        self.state = state_store
        self.faiss = faiss_store
        self.emb = embedding_manager
        self.retriever = retriever

        # 重型解析器延迟加载（import 期无副作用）
        self._text_processor = None
        self._image_processor = None
        self._chunk_manager = None

    # ───────────────────── 延迟初始化重型解析器 ─────────────────────
    def _ensure_text_processor(self):
        if self._text_processor is None:
            from preprocess import TextProcessor
            self._text_processor = TextProcessor()
        return self._text_processor

    def _ensure_image_processor(self):
        if self._image_processor is None:
            from preprocess import ImageProcessor
            self._image_processor = ImageProcessor()
        return self._image_processor

    def _ensure_chunk_manager(self):
        if self._chunk_manager is None:
            from text_chunk import ChunkManager
            self._chunk_manager = ChunkManager()
        return self._chunk_manager

    # ───────────────────── 登记上传 ─────────────────────
    def register_uploaded_file(
        self,
        activity_id: str,
        file_id: str,
        filename: str,
        file_type: str,
        size_bytes: int,
        saved_path: Path,
    ) -> FileRecord:
        """登记文件到状态存储。不触发解析/build（build 单独端点执行，可控并发）。"""
        ext = f".{file_type.lower()}"
        source_type = (
            "image" if ext in settings.upload.supported_image_extensions else "text"
        )
        rec = FileRecord(
            file_id=file_id,
            name=filename,
            activity_id=activity_id,
            file_type=file_type,
            source_type=source_type,
            size_bytes=size_bytes,
            upload_time=datetime.now(),
            parse_status=FileStatus.PENDING,
            raw_path=str(saved_path),
        )
        self.state.upsert_file(rec)
        logger.info(
            "文件登记成功 | aid=%s | file=%s | %dB", activity_id, filename, size_bytes
        )
        return rec

    # ───────────────────── 解析单文件 ─────────────────────
    def _parse_file(self, rec: FileRecord) -> Tuple[str, str]:
        """执行解析。返回 (cleaned_text, source_type)。更新 rec.parse_status。"""
        self.state.update_build(
            rec.activity_id, phase=BuildPhase.PARSING.value, current_file=rec.name
        )
        rec.parse_status = FileStatus.PARSING
        self.state.upsert_file(rec)

        ext = f".{rec.file_type.lower()}"
        path = rec.raw_path

        if ext in settings.upload.supported_text_extensions:
            tp = self._ensure_text_processor()
            text = tp.process_file(path)
            return text, "text"

        # 图片：ImageProcessor.process_image 返回 {type, content, source}
        ip = self._ensure_image_processor()
        result = ip.process_image(path)
        return result["content"], "image"

    # ───────────────────── 构建知识库（activity 维度全量原子重建）─────────
    def build(self, activity_id: str) -> BuildResponse:
        """对 activity_id 下所有文件执行 解析→分块→嵌入→原子重建 FAISS+BM25。

        写操作链路在 self._lock 内序列化，避免并发 build / delete 互相破坏。
        完成后立即可检索（经验 #704548 成功经验 1）。
        """
        files = self.state.files_by_activity(activity_id)
        if not files:
            return BuildResponse(
                activity_id=activity_id,
                ok=False,
                files_processed=0,
                new_chunks=0,
                vector_indexed=self.faiss.total,
                bm25_indexed=self.retriever.total,
                error="该活动下没有任何文件，请先上传。",
            )

        self.state.start_build(activity_id, total_files=len(files))
        all_docs: List[Any] = []                      # List[Document]
        processed_ok = 0
        last_error: Optional[str] = None

        try:
            with self._lock:
                cm = self._ensure_chunk_manager()

                for i, rec in enumerate(files):
                    try:
                        text, source_type = self._parse_file(rec)
                        if not text.strip():
                            rec.parse_status = FileStatus.FAILED
                            rec.error = "解析结果为空"
                            self.state.upsert_file(rec)
                            self.state.update_build(
                                activity_id, completed_files=i + 1
                            )
                            continue

                        self.state.update_build(
                            activity_id,
                            phase=BuildPhase.CHUNKING.value,
                            current_file=rec.name,
                        )
                        docs = cm.split_text(
                            text, source=rec.raw_path, source_type=source_type
                        )
                        rec.chunk_count = len(docs)
                        rec.summary = text[:200]
                        rec.parse_status = FileStatus.CHUNKED
                        self.state.upsert_file(rec)

                        # 预留字段绑定 activity_id / file_id（chunk_manager 基线元数据留空字段）
                        for d in docs:
                            d.metadata["activity_id"] = activity_id
                            d.metadata["file_id"] = rec.file_id
                        all_docs.extend(docs)
                        processed_ok += 1
                        self.state.update_build(
                            activity_id,
                            completed_files=i + 1,
                            total_chunks=len(all_docs),
                        )
                    except Exception as e:  # noqa: BLE001 — 单文件失败不影响其他文件
                        logger.exception("文件解析失败 | file=%s", rec.name)
                        rec.parse_status = FileStatus.FAILED
                        rec.error = str(e)
                        self.state.upsert_file(rec)
                        self.state.update_build(activity_id, completed_files=i + 1)
                        last_error = (
                            f"{rec.name}: {e}" if last_error is None else last_error
                        )

                # 汇总：解析后没有任何可用 chunk，保留旧库（不清空）
                if not all_docs:
                    self.state.finish_build(
                        activity_id,
                        error=last_error or "所有文件解析均未产出可用 chunk",
                    )
                    return BuildResponse(
                        activity_id=activity_id,
                        ok=False,
                        files_processed=processed_ok,
                        new_chunks=0,
                        vector_indexed=self.faiss.total,
                        bm25_indexed=self.retriever.total,
                        error=last_error or "所有文件解析均未产出可用 chunk",
                    )

                # 向量化
                self.state.update_build(activity_id, phase=BuildPhase.EMBEDDING)
                embeddings = self.emb.embed_documents(all_docs)

                # 原子重建 FAISS（库内互斥锁保护 clear → add → save）
                self.state.update_build(activity_id, phase=BuildPhase.SAVING)
                self.faiss.rebuild(embeddings, all_docs)
                self.retriever.rebuild()                           # 从 FAISS 全量重算 BM25

                # 解析成功的文件统一打 READY 标记
                for rec in files:
                    if rec.parse_status == FileStatus.CHUNKED:
                        rec.parse_status = FileStatus.READY
                        self.state.upsert_file(rec)

                self.state.update_build(
                    activity_id,
                    completed_chunks=len(all_docs),
                    phase=BuildPhase.DONE,
                )
                self.state.save()

            # 锁外写 build.finish（避免与 state_store 内部锁嵌套）
            self.state.finish_build(activity_id, error=last_error)
            logger.info(
                "知识库构建完成 | aid=%s | 文件=%d/%d | chunks=%d | vec=%d | bm25=%d",
                activity_id,
                processed_ok,
                len(files),
                len(all_docs),
                self.faiss.total,
                self.retriever.total,
            )
            return BuildResponse(
                activity_id=activity_id,
                ok=(last_error is None and processed_ok == len(files)),
                files_processed=processed_ok,
                new_chunks=len(all_docs),
                vector_indexed=self.faiss.total,
                bm25_indexed=self.retriever.total,
                error=last_error,
            )

        except Exception as e:  # noqa: BLE001 — 顶层兜底，返回结构化错误（不抛 500）
            logger.exception("知识库构建异常 | aid=%s", activity_id)
            self.state.finish_build(activity_id, error=str(e))
            return BuildResponse(
                activity_id=activity_id,
                ok=False,
                files_processed=processed_ok,
                new_chunks=len(all_docs),
                vector_indexed=self.faiss.total,
                bm25_indexed=self.retriever.total,
                error=str(e),
            )

    # ───────────────────── 删除文件：物理删 + 原子 rebuild 剩余 ─────────────────────
    def delete_file(self, activity_id: str, filename: str) -> bool:
        """删除指定素材：物理删源文件 → 从状态移除 → 原子重建 activity 下剩余文件向量库。

        若删除后无剩余文件：faiss.clear() + retriever.clear()（经验 #1219750 成功经验 2，
        清理 index + meta 残留，避免旧索引干扰检索）。
        """
        rec = self.state.get_file_by_name(activity_id, filename)
        if rec is None:
            return False

        with self._lock:
            # 1. 物理删源文件（忽略不存在）
            try:
                p = Path(rec.raw_path)
                if p.exists():
                    p.unlink()
            except Exception as e:  # noqa: BLE001
                logger.warning("删除源文件失败，继续从状态移除 | %s", e)

            # 2. 从状态移除
            self.state.delete_file(rec.file_id)

            # 3. 重建剩余 activity 文件向量库
            remaining = self.state.files_by_activity(activity_id)
            if not remaining:
                self.faiss.clear()
                self.retriever.clear()
                self.faiss.save()
                logger.info("删除最后文件，向量库已清空 | aid=%s", activity_id)
                return True

        # 锁外重走 build（复用 build 作为唯一写入点，经验 #704548 成功经验 2）
        # 注意：build 内部会再次获取 self._lock，故此处必须在锁外调用，避免死锁。
        report = self.build(activity_id)
        logger.info(
            "删除文件后重建完成 | aid=%s | file=%s | ok=%s | new_chunks=%d",
            activity_id,
            filename,
            report.ok,
            report.new_chunks,
        )
        return True
