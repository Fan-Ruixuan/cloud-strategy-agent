"""知识库管理路由（upload/build/status/files/delete + activity/create/list）

严格对齐 docs/图文联动轻量化RAG前端技术栈.md#L118-L129 接口路径表:
    POST   /api/knowledge-base/upload
    POST   /api/knowledge-base/build
    GET    /api/knowledge-base/status
    GET    /api/knowledge-base/files
    DELETE /api/knowledge-base/files/{name}
    POST   /api/activity/create
    GET    /api/activity/list

约束:
    - 单文件 ≤ 20MB, 单次批量 ≤ 8 个文件（前端文档 L114 上传限制）
    - build 端点 同一链路 同步 立即完成 → 下一次 QA 请求即可检索（经验 #704548）
    - 重型副作用（PaddleOCR/BGE 加载）均在 builder 方法内惰性触发，/health 仍轻量可用
    - 不改动存量 RAG 源码，仅通过 Depends 注入 KnowledgeBuilder
"""

import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from starlette.concurrency import run_in_threadpool

from api.deps import get_knowledge_builder, get_state_store
from config import settings
from knowledge.builder import KnowledgeBuilder
from knowledge.models import (
    Activity,
    BuildResponse,
    FileRecord,
    KBStatus,
    UploadFileResponse,
)
from knowledge.state_store import KBStateStore

logger = logging.getLogger(__name__)

router = APIRouter(tags=["knowledge-base", "activity"])

SUPPORTED_EXT = (
    set(settings.upload.supported_text_extensions)
    | set(settings.upload.supported_image_extensions)
)
MAX_BYTES = settings.upload.max_file_size_mb * 1024 * 1024


def _default_activity() -> str:
    """暂未创建活动时的兜底活动 ID（后续 activity/create 正式创建后替换）。"""
    return "default"


# ───────────────────── upload ─────────────────────
@router.post("/api/knowledge-base/upload", response_model=List[UploadFileResponse])
async def upload_files(
    files: List[UploadFile] = File(...),
    activity_id: str = Form(_default_activity()),
    builder: KnowledgeBuilder = Depends(get_knowledge_builder),
) -> List[UploadFileResponse]:
    """批量上传运营图文素材

    仅落盘 + 登记状态；真实解析/分块/入库在 /api/knowledge-base/build 端点同步执行，
    保证构建成功后立即可检索（经验 #704548）。
    """
    if not files:
        raise HTTPException(status_code=400, detail="至少上传 1 个文件")
    if len(files) > settings.upload.max_batch_files:
        raise HTTPException(
            status_code=400,
            detail=f"单次批量最多 {settings.upload.max_batch_files} 个文件",
        )

    uploads_dir = Path(settings.paths.uploads_dir)
    uploads_dir.mkdir(parents=True, exist_ok=True)

    results: List[UploadFileResponse] = []
    for f in files:
        filename = Path(f.filename or uuid.uuid4().hex).name
        ext = Path(filename).suffix.lower()
        if ext not in SUPPORTED_EXT:
            raise HTTPException(
                status_code=400,
                detail=f"不支持的文件类型: {ext}（支持: {sorted(SUPPORTED_EXT)}）",
            )

        # 同步读 bytes（文件 ≤ 20MB，符合前端 L114 上传限制）
        data = await f.read()
        if len(data) > MAX_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"单文件大小超过 {settings.upload.max_file_size_mb}MB",
            )

        file_id = uuid.uuid4().hex[:12]
        # 落盘：activity_id 分桶，避免不同活动同名文件覆盖
        target_dir = uploads_dir / activity_id
        target_dir.mkdir(parents=True, exist_ok=True)
        saved_path = target_dir / filename
        saved_path.write_bytes(data)

        rec = builder.register_uploaded_file(
            activity_id=activity_id,
            file_id=file_id,
            filename=filename,
            file_type=ext.lstrip("."),
            size_bytes=len(data),
            saved_path=saved_path,
        )
        results.append(
            UploadFileResponse(
                file_id=rec.file_id,
                name=rec.name,
                size_bytes=rec.size_bytes,
                file_type=rec.file_type,
                parse_status=rec.parse_status,
                activity_id=rec.activity_id,
                message="上传成功，等待 /build 端点解析入库",
            )
        )
    return results


# ───────────────────── build ─────────────────────
@router.post("/api/knowledge-base/build", response_model=BuildResponse)
async def build_knowledge_base(
    activity_id: str = Form(_default_activity()),
    builder: KnowledgeBuilder = Depends(get_knowledge_builder),
) -> BuildResponse:
    """构建活动向量库：同一请求链路内同步完成，完成后立即可检索（经验 #704548）。

    build() 内部重型（BGE/PaddleOCR 首次调用可能几十秒），放线程池执行避免阻塞事件循环。
    """
    return await run_in_threadpool(builder.build, activity_id)


# ───────────────────── status ─────────────────────
@router.get("/api/knowledge-base/status", response_model=KBStatus)
async def get_kb_status(
    activity_id: str = Query(_default_activity()),
    store: KBStateStore = Depends(get_state_store),
    builder: KnowledgeBuilder = Depends(get_knowledge_builder),
) -> KBStatus:
    """查询解析/向量化进度。"""
    return KBStatus(
        activity_id=activity_id,
        files=store.files_by_activity(activity_id),
        vector_indexed=builder.faiss.total,
        bm25_indexed=builder.retriever.total,
        build=store.build_for(activity_id),
        updated_at=getattr(store, "updated_at", None),
    )


# ───────────────────── files ─────────────────────
@router.get("/api/knowledge-base/files", response_model=List[FileRecord])
async def list_kb_files(
    activity_id: str = Query(_default_activity()),
    page: int = Query(1, ge=1),
    pageSize: int = Query(settings.pagination.page_size, ge=1, le=100),
    store: KBStateStore = Depends(get_state_store),
) -> List[FileRecord]:
    """素材列表分页（前端文档 L113 分页约定：page/pageSize，默认每页 15 条）。"""
    all_files = sorted(
        store.files_by_activity(activity_id),
        key=lambda r: r.upload_time,
        reverse=True,
    )
    start = (page - 1) * pageSize
    return all_files[start : start + pageSize]


# ───────────────────── delete ─────────────────────
@router.delete("/api/knowledge-base/files/{name}")
async def delete_kb_file(
    name: str,
    activity_id: str = Query(_default_activity()),
    builder: KnowledgeBuilder = Depends(get_knowledge_builder),
) -> dict:
    """删除指定素材：物理删源文件 + 原子重建该 activity 下剩余文件向量库
    （经验 #1219750 清理残留索引）。"""
    ok = await run_in_threadpool(builder.delete_file, activity_id, name)
    if not ok:
        raise HTTPException(status_code=404, detail=f"未找到文件: {name}")
    return {"ok": True, "message": f"已删除 {name}，向量库已重建"}


# ───────────────────── activity/create ─────────────────────
@router.post("/api/activity/create", response_model=Activity)
async def create_activity(
    name: str = Form(..., min_length=1, max_length=120),
    activity_id: Optional[str] = Form(None),
    goal: str = Form(""),
    activity_type: str = Form("运营活动"),
    target_audience: str = Form(""),
    channels: List[str] = Form([]),
    store: KBStateStore = Depends(get_state_store),
) -> Activity:
    """新建活动档案（对齐方案 9.3「活动对象」，首批必填做默认值）。"""
    act = Activity(
        activity_id=activity_id or uuid.uuid4().hex[:12],
        name=name,
        goal=goal,
        activity_type=activity_type,
        target_audience=target_audience,
        channels=channels,
        created_at=datetime.now(),
    )
    store.add_activity(act)
    return act


# ───────────────────── activity/list ─────────────────────
@router.get("/api/activity/list", response_model=List[Activity])
async def list_activities(
    page: int = Query(1, ge=1),
    pageSize: int = Query(settings.pagination.page_size, ge=1, le=100),
    store: KBStateStore = Depends(get_state_store),
) -> List[Activity]:
    """活动档案列表（分页）。"""
    acts = store.list_activities()
    start = (page - 1) * pageSize
    return acts[start : start + pageSize]
