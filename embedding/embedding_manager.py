"""
向量嵌入管理模块

全局统一 BGE-base-zh 768 维向量输出，避免维度不匹配入库报错。
使用 transformers 库加载 BGE 中文嵌入模型，CLS token 池化 + L2 归一化。

复用基准工程 EmbeddingManager 核心推理逻辑（禁止重构）:
    1. BGE-base-zh 模型加载（transformers AutoModel / AutoTokenizer）；
    2. CLS token 池化（last_hidden_state[:, 0, :]）；
    3. L2 归一化（torch.nn.functional.normalize）；
    4. torch.no_grad() 关闭梯度计算（CPU 优化，低配设备提速）；
    5. 批量推理（batch_size 从 config 读取）。

兼容性适配:
    - 模型路径、batch_size、设备(cpu/cuda)、归一化开关全部从 config 读取；
    - 新增 embed_documents 方法，兼容 text_chunk.Document 对象列表输入；
    - 对外方法签名保持稳定，为 vector_store 入库提供标准接口。

历史避坑:
    - 向量维度不匹配报错：全局统一 BGE 768 维输出，维度对齐；
    - CPU 推理卡顿：torch.no_grad() 关闭梯度、开启归一化、精简推理参数。
"""

import logging
from typing import List

import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer

from config import settings
from text_chunk import Document

logger = logging.getLogger(__name__)


class EmbeddingManager:
    """BGE-base-zh 向量嵌入管理器

    全局统一 768 维向量输出，为 FAISS 向量库和 BM25 混合检索
    提供标准嵌入接口。

    对外接口:
        get_embedding(text)           — 单文本向量化
        get_embeddings(texts)          — 批量文本向量化
        embed_documents(documents)     — Document 对象列表向量化
    """

    def __init__(self):
        """初始化嵌入管理器

        从 config 读取模型名称、维度、batch_size、设备、归一化开关等
        全部参数，加载 BGE-base-zh 模型与 tokenizer。
        """
        self.model_name = settings.embedding.model_name
        self.dimension = settings.embedding.dimension
        self.batch_size = settings.embedding.batch_size
        self.cache_dir = settings.embedding.cache_dir or None
        self.device = settings.embedding.device
        self.normalize = settings.embedding.normalize

        logger.info(
            "正在加载嵌入模型: %s (device=%s, batch_size=%d, normalize=%s)",
            self.model_name,
            self.device,
            self.batch_size,
            self.normalize,
        )

        try:
            self.tokenizer = AutoTokenizer.from_pretrained(
                self.model_name, cache_dir=self.cache_dir
            )
            self.model = AutoModel.from_pretrained(
                self.model_name, cache_dir=self.cache_dir
            )
            self.model.to(self.device)
            self.model.eval()
        except Exception as e:
            logger.error("嵌入模型加载失败 [%s]: %s", self.model_name, e)
            raise

        logger.info("嵌入模型加载完成，输出维度: %d", self.dimension)

    def get_embedding(self, text: str) -> np.ndarray:
        """单文本向量化

        Args:
            text: 待向量化的文本

        Returns:
            768 维 numpy 向量数组
        """
        return self.get_embeddings([text])[0]

    def get_embeddings(self, texts: List[str]) -> List[np.ndarray]:
        """批量文本向量化

        按 batch_size 分批推理，CLS token 池化 + L2 归一化，
        torch.no_grad() 关闭梯度计算，CPU 推理优化。

        核心推理逻辑（禁止重构）:
            1. tokenizer 编码（padding + truncation, max_length=512）；
            2. model 前向推理；
            3. CLS token 池化（last_hidden_state[:, 0, :]）；
            4. L2 归一化（torch.nn.functional.normalize）；
            5. torch.no_grad() 无梯度推理。

        Args:
            texts: 待向量化的文本列表

        Returns:
            向量数组列表，与输入文本一一对应
        """
        if not texts:
            return []

        all_embeddings: List[np.ndarray] = []

        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]

            try:
                inputs = self.tokenizer(
                    batch,
                    return_tensors="pt",
                    padding=True,
                    truncation=True,
                    max_length=512,
                )
                inputs = {k: v.to(self.device) for k, v in inputs.items()}

                with torch.no_grad():
                    outputs = self.model(**inputs)
                    # CLS token 池化：取 last_hidden_state 的第一个 token
                    embeddings = outputs.last_hidden_state[:, 0, :]
                    # L2 归一化
                    if self.normalize:
                        embeddings = torch.nn.functional.normalize(embeddings, dim=1)

                for emb in embeddings:
                    all_embeddings.append(emb.cpu().numpy())

            except Exception as e:
                logger.error(
                    "批量向量化失败 [batch %d-%d]: %s",
                    i,
                    i + len(batch),
                    e,
                )
                raise

        return all_embeddings

    def embed_documents(self, documents: List[Document]) -> List[np.ndarray]:
        """Document 对象列表向量化

        兼容 text_chunk.ChunkManager.split_text() 输出的 Document 对象列表，
        提取 page_content 进行批量向量化，输出向量数组与文档一一对应。

        管线衔接:
            上游: text_chunk.ChunkManager.split_text() → List[Document]
            下游: vector_store.FAISSStore.add_documents() 入库

        Args:
            documents: Document 对象列表（来自 text_chunk 输出）

        Returns:
            向量数组列表，与输入文档一一对应，维度固定 768
        """
        texts = [doc.page_content for doc in documents]
        logger.info("开始向量化 %d 个文档分块", len(texts))
        embeddings = self.get_embeddings(texts)

        # 维度安全校验，防止入库时维度不匹配
        if embeddings:
            actual_dim = embeddings[0].shape[0]
            if actual_dim != self.dimension:
                logger.error(
                    "向量维度不匹配: 期望 %d, 实际 %d", self.dimension, actual_dim
                )
                raise ValueError(
                    f"向量维度不匹配: 期望 {self.dimension}, 实际 {actual_dim}"
                )

        logger.info("向量化完成，生成 %d 个 %d 维向量", len(embeddings), self.dimension)
        return embeddings
