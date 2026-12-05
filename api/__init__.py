"""api 前后端交互接口包

提供 REST 同步接口 + SSE 流式问答接口，封装 qa.QAEngine。
新增模块，不改动任何存量源码。

模块组成:
    - app: FastAPI 应用工厂
    - schemas: 请求/响应 Pydantic 模型
    - deps: RAG 全链路单例依赖注入
    - qa_routes: SSE 流式 + 同步调试路由
"""

import os

# ── Windows OpenMP 运行时冲突规避（必须在 torch/paddle/faiss 导入前设置）──
# 现象: PyTorch (libiomp5md) 与 PaddlePaddle/faiss (libomp140) 同进程共存时，
#       QA 流式首次触发 torch 推理会触发
#       "OMP: Error #15: Initializing libomp140 ... found libiomp5md already initialized"
#       导致 C 层崩溃、进程退出、SSE 连接被强制中断。
# 解法: 官方提示的 workaround，允许多份 OpenMP 共存（setdefault 不覆盖用户已设值）。
# 位置: api 包入口，任何启动方式（python main.py / uvicorn api.app:app）均先经过此处，
#       早于 embedding/torch、preprocess/paddle 的延迟导入。
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
