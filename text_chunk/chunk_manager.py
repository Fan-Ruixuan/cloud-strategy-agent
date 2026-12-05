"""
双层分块核心模块

自研递归分割器，脱离 LangChain 版本依赖，实现父子双层分块策略:
    - 子块（256 token，重叠 32 token）：负责细节精准检索；
    - 父块（768 token，重叠 64 token）：负责补齐上下文；
    - 分片带元数据绑定父子 ID，检索后自动向上扩展父块内容。

复用基准工程 RecursiveTextSplitter + ChunkManager 核心逻辑，仅做以下兼容性适配:
    1. 分块参数从 config.settings 读取，禁止硬编码阈值；
    2. 本地定义 Document 数据结构，兼容 langchain_core.documents.Document 接口，
       彻底脱离 LangChain 依赖；
    3. 元数据扩展预留字段（activity_id / file_id / tags / page_or_position），
       为后续向量入库、检索溯源、运营标签过滤预留；
    4. 对外类名、方法签名、核心算法逻辑保持不变。

历史避坑:
    - 目录命名冲突：chunk/ 与 Python 标准库冲突，统一命名 text_chunk/；
    - LangChain 版本兼容：RecursiveCharacterTextSplitter 无法稳定导入，
      手动实现递归分割逻辑，脱离 LangChain 依赖。
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from config import settings

logger = logging.getLogger(__name__)


# ───────────────────── 文档分块数据结构 ─────────────────────


@dataclass
class Document:
    """文档分块数据结构

    兼容 langchain_core.documents.Document 接口，提供 page_content 和 metadata
    两个核心属性，确保下游向量入库、混合检索模块无缝对接。

    Attributes:
        page_content: 分块文本内容
        metadata: 元数据字典，包含父子块 ID、来源、类型等溯源信息
    """

    page_content: str
    metadata: Dict = field(default_factory=dict)


# ───────────────────── 自研递归文本分割器 ─────────────────────


class RecursiveTextSplitter:
    """自研递归文本分割器

    按分隔符优先级递归分割文本，当某段文本超过 chunk_size 时，
    依次尝试下一级分隔符进行更细粒度分割，直至最终按固定长度切割。

    分隔符优先级（中文 + 英文混合文档）:
        段落分隔 → 换行分隔 → 中文句号 → 中文叹号 → 中文问号
        → 英文句号 → 英文叹号 → 英文问号 → 空格 → 固定长度

    核心算法逻辑复用基准实现，禁止重构。
    """

    def __init__(
        self,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
        separators: Optional[List[str]] = None,
    ):
        """初始化递归分割器

        Args:
            chunk_size: 分块大小（字符数），None 时读取 config 子块默认值
            chunk_overlap: 分块重叠（字符数），None 时读取 config 子块默认值
            separators: 分割符优先级列表，None 时使用默认中英文分隔符
        """
        self.chunk_size = (
            chunk_size if chunk_size is not None else settings.chunk.child_chunk_size
        )
        self.chunk_overlap = (
            chunk_overlap
            if chunk_overlap is not None
            else settings.chunk.child_chunk_overlap
        )
        self.separators = separators or [
            "\n\n",
            "\n",
            "。",
            "！",
            "？",
            ".",
            "!",
            "?",
            " ",
            "",
        ]

    def _split_text(self, text: str, separators: List[str]) -> List[str]:
        """递归分割文本

        按分隔符优先级递归分割，当某段文本超过 chunk_size 时，
        尝试下一级分隔符进行更细粒度分割。

        Args:
            text: 待分割文本
            separators: 当前可用的分隔符列表（按优先级排序）

        Returns:
            分割后的文本块列表
        """
        # 基础情形1：分隔符列表为空，按固定长度切割
        if not separators:
            chunks = [
                text[i : i + self.chunk_size]
                for i in range(0, len(text), self.chunk_size - self.chunk_overlap)
            ]
            return chunks

        separator = separators[0]

        # 基础情形2：分隔符为空字符串，按固定长度切割
        if separator == "":
            chunks = [
                text[i : i + self.chunk_size]
                for i in range(0, len(text), self.chunk_size - self.chunk_overlap)
            ]
            return chunks

        # 按当前分隔符切分文本
        parts = text.split(separator)
        chunks = []
        current_chunk = parts[0] if parts else ""

        for part in parts[1:]:
            combined = current_chunk + separator + part

            if len(combined) <= self.chunk_size:
                # 合并后未超限，继续累积
                current_chunk = combined
            else:
                # 合并后超限，保存当前块，处理新段
                if current_chunk:
                    chunks.append(current_chunk)

                if len(part) > self.chunk_size:
                    # 新段本身超限，递归用下一级分隔符分割
                    sub_chunks = self._split_text(part, separators[1:])
                    chunks.extend(sub_chunks)
                    current_chunk = ""
                else:
                    # 新段未超限，开始新累积
                    current_chunk = part

        if current_chunk:
            chunks.append(current_chunk)

        return chunks

    def split_text(self, text: str) -> List[str]:
        """分割文本入口

        Args:
            text: 待分割文本

        Returns:
            分割后的文本块列表
        """
        return self._split_text(text, self.separators)


# ───────────────────── 双层父子分块管理器 ─────────────────────


class ChunkManager:
    """双层父子分块管理器

    先用父块分割器生成大块（768 token），再对每个父块用子块分割器
    生成小块（256 token），建立父子关联 ID，检索时自动向上扩展父块
    补齐完整上下文。

    分块硬性参数（禁止修改）:
        子块: 256 token，重叠 32 token
        父块: 768 token，重叠 64 token

    对外接口:
        split_text(text, source, source_type) — 双层分块入口
    """

    def __init__(
        self,
        child_chunk_size: Optional[int] = None,
        child_chunk_overlap: Optional[int] = None,
        parent_chunk_size: Optional[int] = None,
        parent_chunk_overlap: Optional[int] = None,
    ):
        """初始化双层分块管理器

        所有参数 None 时从 config.settings 读取默认值，禁止硬编码阈值。

        Args:
            child_chunk_size: 子块大小，None 时读取 config（256）
            child_chunk_overlap: 子块重叠，None 时读取 config（32）
            parent_chunk_size: 父块大小，None 时读取 config（768）
            parent_chunk_overlap: 父块重叠，None 时读取 config（64）
        """
        self.child_splitter = RecursiveTextSplitter(
            chunk_size=child_chunk_size or settings.chunk.child_chunk_size,
            chunk_overlap=child_chunk_overlap or settings.chunk.child_chunk_overlap,
        )
        self.parent_splitter = RecursiveTextSplitter(
            chunk_size=parent_chunk_size or settings.chunk.parent_chunk_size,
            chunk_overlap=parent_chunk_overlap or settings.chunk.parent_chunk_overlap,
        )
        logger.info(
            "ChunkManager 初始化完成 | 父块: %d/%d | 子块: %d/%d",
            settings.chunk.parent_chunk_size,
            settings.chunk.parent_chunk_overlap,
            settings.chunk.child_chunk_size,
            settings.chunk.child_chunk_overlap,
        )

    def split_text(
        self,
        text: str,
        source: str = "",
        source_type: str = "text",
    ) -> List[Document]:
        """双层分块：先生成父块，再对每个父块生成子块

        管线衔接:
            上游: preprocess.TextProcessor.process_file() 输出清洗文本
            下游: embedding.EmbeddingManager 向量化 → vector_store.FAISSStore 入库

        元数据结构（基线规范 + 预留字段）:
            基线字段:
                - chunk_type: "parent" 或 "child"
                - chunk_id: 唯一块标识（parent_0 / child_0_1）
                - parent_id: 父块 ID（子块关联父块，父块为 None）
                - child_ids: 子块 ID 列表（仅父块持有）
                - source: 来源文件路径
                - source_type: 来源类型（"text" / "image"）
            预留字段（后续业务层填充）:
                - activity_id: 所属活动 ID
                - file_id: 所属文件 ID
                - tags: 运营标签列表
                - page_or_position: 页码或位置

        Args:
            text: 待分块文本（来自 preprocess 清洗输出）
            source: 来源文件路径，用于溯源
            source_type: 来源类型，"text" 或 "image"

        Returns:
            Document 对象列表（父块在前，子块在后，带完整元数据）
        """
        parent_chunks = self.parent_splitter.split_text(text)
        all_chunks: List[Document] = []
        parent_id = 0

        for parent_text in parent_chunks:
            child_chunks = self.child_splitter.split_text(parent_text)

            # ── 创建父块 Document ──
            parent_doc = Document(
                page_content=parent_text,
                metadata={
                    # 基线字段
                    "chunk_type": "parent",
                    "parent_id": None,
                    "child_ids": [],
                    "source": source,
                    "source_type": source_type,
                    "chunk_id": f"parent_{parent_id}",
                    # 预留字段：后续业务层填充
                    "activity_id": None,
                    "file_id": None,
                    "tags": [],
                    "page_or_position": None,
                },
            )
            all_chunks.append(parent_doc)

            # ── 创建子块 Document ──
            child_ids = []
            for child_idx, child_text in enumerate(child_chunks):
                child_id = f"child_{parent_id}_{child_idx}"
                child_ids.append(child_id)

                child_doc = Document(
                    page_content=child_text,
                    metadata={
                        # 基线字段
                        "chunk_type": "child",
                        "parent_id": f"parent_{parent_id}",
                        "source": source,
                        "source_type": source_type,
                        "chunk_id": child_id,
                        # 预留字段：后续业务层填充
                        "activity_id": None,
                        "file_id": None,
                        "tags": [],
                        "page_or_position": None,
                    },
                )
                all_chunks.append(child_doc)

            # 回填父块的子块 ID 列表
            parent_doc.metadata["child_ids"] = child_ids
            parent_id += 1

        logger.info(
            "分块完成 | 来源: %s | 类型: %s | 父块: %d | 总块数: %d",
            source or "N/A",
            source_type,
            parent_id,
            len(all_chunks),
        )

        return all_chunks
