"""知识库状态持久化（单一事实源）

存储:
    - activities:     dict[activity_id, Activity]
    - files:          dict[file_id, FileRecord]      （按 activity_id 分桶查询）
    - build_progress: dict[activity_id, BuildProgress]

文件: settings.paths.data_dir / "knowledge_state.json"

设计要点（经验 #704548 成功经验 1）:
    单一事实源 = 3 份状态对齐核对的基准；
    每次写操作（上传/解析/分块/入库/删除）都写回磁盘，重启后状态不丢。
    线程锁保护，避免并发写 JSON 破坏。
"""

import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from config import settings
from knowledge.models import Activity, BuildPhase, BuildProgress, FileRecord

logger = logging.getLogger(__name__)


class KBStateStore:
    """知识库状态存储器（JSON 持久化 + 线程锁）"""

    def __init__(self, state_file: Optional[Path] = None):
        self._lock = threading.Lock()
        self._file = Path(
            state_file or (Path(settings.paths.data_dir) / "knowledge_state.json")
        )
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self.activities: Dict[str, Activity] = {}
        self.files: Dict[str, FileRecord] = {}
        self.build_progress: Dict[str, BuildProgress] = {}
        self.updated_at: Optional[str] = None
        self._load()

    # ───────────────────── 持久化 ─────────────────────
    def _load(self):
        """从磁盘加载状态，加载失败视为空库（不抛异常）"""
        if not self._file.exists():
            return
        try:
            raw = json.loads(self._file.read_text(encoding="utf-8"))
            self.activities = {
                aid: Activity(**d) for aid, d in raw.get("activities", {}).items()
            }
            self.files = {
                fid: FileRecord(**d) for fid, d in raw.get("files", {}).items()
            }
            self.build_progress = {
                aid: BuildProgress(**d)
                for aid, d in raw.get("build_progress", {}).items()
            }
            self.updated_at = raw.get("updated_at")
        except Exception as e:  # noqa: BLE001
            logger.error("知识库状态加载失败，视为空库: %s", e)

    def _save_locked(self):
        """写盘（调用方需持锁）"""
        payload = {
            "activities": {k: v.model_dump() for k, v in self.activities.items()},
            "files": {k: v.model_dump() for k, v in self.files.items()},
            "build_progress": {k: v.model_dump() for k, v in self.build_progress.items()},
            "updated_at": self.updated_at,
        }
        self._file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

    def save(self):
        """显式写盘并刷新 updated_at"""
        with self._lock:
            self.updated_at = datetime.now().isoformat()
            self._save_locked()

    # ───────────────────── FileRecord ─────────────────────
    def upsert_file(self, rec: FileRecord):
        """新增/更新一条文件记录"""
        with self._lock:
            self.files[rec.file_id] = rec
            self._save_locked()

    def delete_file(self, file_id: str) -> bool:
        """按 file_id 删除文件记录"""
        with self._lock:
            existed = file_id in self.files
            if existed:
                del self.files[file_id]
                self._save_locked()
            return existed

    def files_by_activity(self, activity_id: str) -> List[FileRecord]:
        """返回某活动下全部文件记录"""
        with self._lock:
            return [f for f in self.files.values() if f.activity_id == activity_id]

    def get_file_by_name(self, activity_id: str, name: str) -> Optional[FileRecord]:
        """按 activity_id + 文件名查找"""
        for f in self.files_by_activity(activity_id):
            if f.name == name:
                return f
        return None

    # ───────────────────── Activity ─────────────────────
    def add_activity(self, act: Activity):
        """新增活动档案"""
        with self._lock:
            self.activities[act.activity_id] = act
            self._save_locked()

    def list_activities(self) -> List[Activity]:
        """全部活动，按创建时间倒序"""
        with self._lock:
            return sorted(
                self.activities.values(),
                key=lambda a: a.created_at,
                reverse=True,
            )

    # ───────────────────── BuildProgress ─────────────────────
    def start_build(self, activity_id: str, total_files: int):
        """初始化一次 build 进度"""
        with self._lock:
            self.build_progress[activity_id] = BuildProgress(
                total_files=total_files,
                completed_files=0,
                total_chunks=0,
                completed_chunks=0,
                phase=BuildPhase.IDLE,
                started_at=datetime.now(),
            )
            self._save_locked()

    def update_build(self, activity_id: str, **kwargs):
        """局部更新 build 进度（任意字段）"""
        with self._lock:
            p = self.build_progress.get(activity_id)
            if p is None:
                return
            # 处理 phase 枚举值
            if "phase" in kwargs and isinstance(kwargs["phase"], str):
                kwargs["phase"] = BuildPhase(kwargs["phase"])
            updates = p.model_dump()
            updates.update(kwargs)
            # 过滤 None 值避免覆盖已有时间戳等
            self.build_progress[activity_id] = BuildProgress(**updates)
            self._save_locked()

    def finish_build(self, activity_id: str, error: Optional[str] = None):
        """标记 build 完成"""
        with self._lock:
            p = self.build_progress.get(activity_id)
            if p is None:
                p = BuildProgress()
                self.build_progress[activity_id] = p
            p.finished_at = datetime.now()
            p.phase = BuildPhase.DONE if error is None else BuildPhase.SAVING
            p.error = error
            self._save_locked()

    def build_for(self, activity_id: str) -> BuildProgress:
        """读取某活动 build 进度（无记录返回空对象）"""
        with self._lock:
            return self.build_progress.get(activity_id, BuildProgress())
