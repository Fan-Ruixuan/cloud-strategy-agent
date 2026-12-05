"""
图片预处理模块

针对运营图文素材做双分支智能处理：
    - 代码截图分支：灰度降噪 + 高斯模糊预处理，提升低质量截图识别率，
      精准提取截图中代码、注释、配置参数，低置信度结果过滤；
    - 架构流程图分支：OCR 提取图中所有文字信息，自动拼接为结构化描述文本，
      将不可检索的图形信息转化为可检索的文本内容。

所有图片强制走灰度、高斯模糊、二值化预处理，规避图片识别效果差的历史缺陷。

复用基准工程 ImageProcessor 核心逻辑，仅做以下兼容性适配:
    1. OCR 低置信度过滤阈值从 config 配置读取；
    2. 增加标准化日志和异常捕获，打印标准化日志；
    3. 对外调用签名（方法名、参数、返回类型）保持不变。

历史避坑:
    - 图片识别效果差：所有图片强制走灰度、高斯模糊、二值化预处理；
    - PaddleOCR 初始化时打印大量 DEBUG 日志，属于正常行为；
    - PaddleOCR 首次运行自动下载轻量识别模型到 ~/.paddleocr/ 目录。
"""

import logging
import os

import cv2
import numpy as np
from paddleocr import PaddleOCR

from config import settings

logger = logging.getLogger(__name__)


class ImageProcessor:
    """图片 OCR 结构化提取处理器

    区分代码截图、架构流程图两类图片做专项解析，低置信度文字过滤。
    所有图片强制走灰度降噪 + 高斯模糊 + 二值化预处理。

    对外接口:
        preprocess_image(image_path)                — OpenCV 图像预处理
        extract_text_from_image(image_path, ...)     — PaddleOCR 文字提取
        analyze_code_screenshot(image_path)          — 代码截图专项解析
        analyze_flowchart(image_path)                — 架构流程图解析
        process_image(image_path)                    — 统一处理：自动识别类型并解析
    """

    def __init__(self):
        """初始化图片处理器

        初始化 PaddleOCR 中文识别引擎，配置低置信度过滤阈值。
        PaddleOCR 首次运行自动下载轻量识别模型。
        """
        self.ocr = PaddleOCR(use_angle_cls=True, lang="ch", use_gpu=False)
        self.confidence_threshold = settings.retrieval.ocr_confidence_threshold
        logger.info(
            "ImageProcessor 初始化完成，置信度阈值: %.2f",
            self.confidence_threshold,
        )

    def preprocess_image(self, image_path: str):
        """OpenCV 图像预处理：灰度转换、高斯模糊降噪、二值化

        所有图片强制走三步预处理，提升低质量截图识别效果：
            1. 灰度转换（cv2.COLOR_BGR2GRAY）；
            2. 高斯模糊降噪（kernel 3x3）；
            3. OSTU 自适应二值化。

        Args:
            image_path: 图片文件路径

        Returns:
            预处理后的二值化图像（numpy ndarray）

        Raises:
            ValueError: 无法读取图片文件
        """
        img = cv2.imread(image_path)
        if img is None:
            raise ValueError(f"无法读取图片: {image_path}")

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (3, 3), 0)

        _, thresh = cv2.threshold(
            blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )

        return thresh

    def extract_text_from_image(
        self, image_path: str, use_preprocess: bool = True
    ) -> str:
        """使用 PaddleOCR 提取图片中的文字内容

        Args:
            image_path: 图片文件路径
            use_preprocess: 是否进行 OpenCV 预处理，默认 True

        Returns:
            提取的文字内容，多行文本以换行符连接
        """
        try:
            if use_preprocess:
                processed_img = self.preprocess_image(image_path)
                result = self.ocr.ocr(processed_img, cls=True)
            else:
                result = self.ocr.ocr(image_path, cls=True)

            text_lines = []
            if result and result[0]:
                for line in result[0]:
                    if line[1] and len(line[1]) > 0:
                        text_lines.append(line[1][0])

            return "\n".join(text_lines)

        except ValueError:
            logger.error("图片预处理失败: %s", image_path)
            raise
        except Exception as e:
            logger.error("OCR 文字提取失败 [%s]: %s", image_path, e)
            raise

    def analyze_code_screenshot(self, image_path: str) -> dict:
        """代码截图专项解析：预处理 + OCR 提取，过滤低置信度结果

        对 OCR 识别结果按置信度过滤，低于阈值的识别文本不作为确定事实。

        Args:
            image_path: 图片文件路径

        Returns:
            解析结果字典:
                {"type": "code", "content": 代码文本, "source": 图片路径}
        """
        try:
            processed_img = self.preprocess_image(image_path)
            result = self.ocr.ocr(processed_img, cls=True)

            code_lines = []
            if result and result[0]:
                for line in result[0]:
                    if line[1] and len(line[1]) > 0:
                        confidence = line[1][1]
                        if confidence > self.confidence_threshold:
                            code_lines.append(line[1][0])

            code_text = "\n".join(code_lines)
            return {"type": "code", "content": code_text, "source": image_path}

        except ValueError:
            logger.error("代码截图预处理失败: %s", image_path)
            raise
        except Exception as e:
            logger.error("代码截图解析失败 [%s]: %s", image_path, e)
            raise

    def analyze_flowchart(self, image_path: str) -> dict:
        """架构流程图解析：提取文字并生成结构化描述

        通过 OCR 提取图中所有文字信息，自动拼接为结构化描述文本，
        将不可检索的图形信息转化为可检索的文本内容。

        Args:
            image_path: 图片文件路径

        Returns:
            解析结果字典:
                {"type": "flowchart", "content": 结构化描述, "source": 图片路径}
        """
        try:
            text = self.extract_text_from_image(image_path, use_preprocess=True)

            structured_desc = f"【架构流程图描述】\n"
            structured_desc += f"图片来源: {os.path.basename(image_path)}\n"
            structured_desc += f"图中文字内容:\n{text}\n"
            structured_desc += "\n【解析说明】\n"
            structured_desc += "该图片为技术架构图或流程图，包含上述文字描述的模块和流程信息。"

            return {
                "type": "flowchart",
                "content": structured_desc,
                "source": image_path,
            }

        except Exception as e:
            logger.error("流程图解析失败 [%s]: %s", image_path, e)
            raise

    def process_image(self, image_path: str) -> dict:
        """统一处理图片：自动识别类型并解析

        先提取全部文字，通过代码关键词判断图片类型:
            - 含代码关键词（def/class/import/from/=/;等）→ 代码截图分支
            - 不含代码关键词 → 架构流程图分支

        Args:
            image_path: 图片文件路径

        Returns:
            解析结果字典（type 为 "code" 或 "flowchart"）
        """
        try:
            text = self.extract_text_from_image(image_path, use_preprocess=True)

            code_keywords = [
                "def ",
                "class ",
                "import ",
                "from ",
                "=",
                ";",
                "{",
                "}",
                "//",
                "#",
            ]
            has_code = any(keyword in text for keyword in code_keywords)

            if has_code:
                logger.info("图片识别为代码截图类型: %s", image_path)
                return self.analyze_code_screenshot(image_path)
            else:
                logger.info("图片识别为架构流程图类型: %s", image_path)
                return self.analyze_flowchart(image_path)

        except Exception as e:
            logger.error("图片统一处理失败 [%s]: %s", image_path, e)
            raise
