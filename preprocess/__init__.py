"""preprocess 预处理模块包

提供多格式文本解析清洗和图片 OCR 结构化提取能力，
是双层分块、向量嵌入、混合检索的上游数据入口。

模块组成:
    - TextProcessor: 统一解析 TXT/MD/PDF/DOCX，清洗冗余换行、乱码
    - ImageProcessor: OpenCV 降噪预处理 + PaddleOCR 中文文字识别
"""

# 延迟导入：ImageProcessor 依赖 PaddleOCR（重型可选依赖），
# 顶层导入会导致纯文本解析链路在未安装 paddleocr 时也无法使用。
# 保持 `from preprocess import TextProcessor / ImageProcessor` 的原有调用方式不变。
__all__ = ["TextProcessor", "ImageProcessor"]


def __getattr__(name: str):
    if name == "TextProcessor":
        from preprocess.text_processor import TextProcessor
        return TextProcessor
    if name == "ImageProcessor":
        from preprocess.image_processor import ImageProcessor
        return ImageProcessor
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
