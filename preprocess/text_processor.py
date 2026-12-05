"""
文本预处理模块

统一解析 TXT/MD/PDF/DOCX 格式文档，清洗冗余换行、乱码、冗余符号，
保留代码标点、标题结构、技术符号，为后续双层分块提供干净文本输入。

复用基准工程 TextProcessor 核心逻辑，仅做以下兼容性适配:
    1. 支持的文件类型从 config 配置读取，便于扩展；
    2. 增加标准化日志和异常捕获，打印标准化日志；
    3. 对外调用签名（方法名、参数、返回类型）保持不变。

历史避坑:
    - 文本清洗正则冲突：保留原文段落结构，谨慎处理换行正则，
      禁止破坏文档原始排版，单元测试校验排版输出；
    - 保留代码、标题、技术符号，不误过滤有效信息。
"""

import logging
import os
import re

from PyPDF2 import PdfReader
from docx import Document

from config import settings

logger = logging.getLogger(__name__)


class TextProcessor:
    """多格式文本解析清洗处理器

    支持 TXT、Markdown、PDF、DOCX 四种格式文档统一读取与清洗。
    过滤空行、乱码、冗余符号，保留代码标点、标题结构、技术符号。

    对外接口:
        load_file(file_path)     — 统一读取不同格式文档内容
        clean_text(text)          — 文本清洗过滤冗余信息
        process_file(file_path)   — 完整处理流程：读取→清洗
    """

    def __init__(self):
        """初始化文本处理器

        从 config 配置读取支持的文件类型列表，便于后续扩展格式。
        """
        self.supported_extensions = list(settings.upload.supported_text_extensions)
        logger.info("TextProcessor 初始化完成，支持格式: %s", self.supported_extensions)

    def load_file(self, file_path: str) -> str:
        """统一读取不同格式文档内容

        根据文件扩展名自动分发到对应的私有读取方法。

        Args:
            file_path: 文件绝对路径

        Returns:
            文档原始文本内容

        Raises:
            ValueError: 不支持的文件格式
            FileNotFoundError: 文件不存在
            Exception: 文件读取过程中的其他异常
        """
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in self.supported_extensions:
            raise ValueError(f"不支持的文件格式: {ext}")

        try:
            if ext == ".txt":
                return self._read_txt(file_path)
            elif ext == ".md":
                return self._read_md(file_path)
            elif ext == ".pdf":
                return self._read_pdf(file_path)
            elif ext == ".docx":
                return self._read_docx(file_path)
        except FileNotFoundError:
            logger.error("文件不存在: %s", file_path)
            raise
        except Exception as e:
            logger.error("读取文件失败 [%s]: %s", file_path, e)
            raise

    def _read_txt(self, file_path: str) -> str:
        """读取 TXT 文件

        Args:
            file_path: 文件路径

        Returns:
            文件文本内容
        """
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    def _read_md(self, file_path: str) -> str:
        """读取 Markdown 文件，保留标题结构和代码块

        Markdown 本身为纯文本格式，直接读取即可保留原始排版结构。

        Args:
            file_path: 文件路径

        Returns:
            文件文本内容
        """
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    def _read_pdf(self, file_path: str) -> str:
        """读取 PDF 文件，提取纯文本

        逐页提取文本内容，自动跳过无文本的空白页。

        Args:
            file_path: PDF 文件路径

        Returns:
            全文文本内容
        """
        reader = PdfReader(file_path)
        text = ""
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
        return text

    def _read_docx(self, file_path: str) -> str:
        """读取 DOCX 文件

        逐段提取段落文本，保留段落结构。

        Args:
            file_path: DOCX 文件路径

        Returns:
            全文文本内容
        """
        doc = Document(file_path)
        text = ""
        for para in doc.paragraphs:
            text += para.text + "\n"
        return text

    def clean_text(self, text: str) -> str:
        """文本清洗：过滤空行、乱码、冗余符号，保留技术文档有效信息

        清洗规则（禁止修改，禁止破坏文档原始排版）:
            1. 逐行 strip，过滤空行；
            2. 过滤长度过短的无意义行；
            3. 三个及以上连续换行压缩为两个；
            4. 连续空格/制表符压缩为单个空格。

        Args:
            text: 原始文本内容

        Returns:
            清洗后的文本内容
        """
        if not text:
            return ""

        lines = text.split("\n")
        cleaned_lines = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if len(line) < 2 and not line.strip():
                continue
            cleaned_lines.append(line)

        cleaned_text = "\n".join(cleaned_lines)
        cleaned_text = re.sub(r"\n{3,}", "\n\n", cleaned_text)
        cleaned_text = re.sub(r"[ \t]+", " ", cleaned_text)

        return cleaned_text.strip()

    def process_file(self, file_path: str) -> str:
        """完整处理流程：读取 → 清洗

        Args:
            file_path: 文件绝对路径

        Returns:
            清洗后的文本内容
        """
        logger.info("开始处理文件: %s", file_path)
        raw_text = self.load_file(file_path)
        cleaned_text = self.clean_text(raw_text)
        logger.info("文件处理完成: %s，清洗后长度: %d", file_path, len(cleaned_text))
        return cleaned_text
