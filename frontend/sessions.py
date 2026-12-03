# -*- coding: utf-8 -*-
"""本地会话记录：每次“新建对话”对应一份 JSON 快照。

Chainlit 未启用数据层时，新建对话会清空当前页面；这里把会话关键事件、
上传图像和关联 case 保存到 ``frontend_runtime/sessions``，供首页历史列表
只读打开。只记录前端展示所需的最小信息，不复制 case 内的推理产物。
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

SESSION_SCHEMA = "tcm-frontend-session/v1"
SESSION_ROOT = Path(__file__).resolve().parents[1] / "frontend_runtime" / "sessions"
_SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
_MAX_EVENTS = 300

STATUS_LABELS = {
    "new": "新建",
    "waiting_upload": "等待上传",
    "waiting_tag": "等待样品代号",
    "running": "运行中",
    "completed": "已完成",
    "failed": "失败",
    "cancelled": "已取消",
    "interrupted": "已中断",
}


def status_label(value):
    return STATUS_LABELS.get(str(value or ""), str(value or "未知"))

logger = logging.getLogger(__name__)


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def format_time(value):
    """把 ISO 时间显示成 ``MM-DD HH:MM``；非法值原样返回。"""
    try:
        return datetime.fromisoformat(str(value)).strftime("%m-%d %H:%M")
    except (TypeError, ValueError):
        return str(value or "")


def to_timestamp(value):
    """把 ISO 时间转成排序用时间戳；非法值返回 0。"""
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _defaults(data, session_id):
    data.setdefault("schema", SESSION_SCHEMA)
    data.setdefault("id", session_id)
    data.setdefault("created_at", _now())
    data.setdefault("updated_at", data["created_at"])
    data.setdefault("title", "新会话")
    data.setdefault("subject", None)
    data.setdefault("status", "new")
    data.setdefault("views", [])
    data.setdefault("upload_count", 0)
    data.setdefault("runs", [])
    data.setdefault("events", [])
    return data


def _read(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or data.get("schema") != SESSION_SCHEMA:
        return None
    return _defaults(data, Path(path).stem)


def _has_content(data):
    return bool(data.get("events") or data.get("runs") or data.get("views"))


def _display_title(data):
    title = str(data.get("title") or "").strip()
    if title and title != "新会话":
        return title
    for event in data.get("events") or []:
        if isinstance(event, dict) and event.get("kind") == "user":
            text = str(event.get("text") or "").strip().replace("\n", " ")
            if text:
                return text[:24] + ("…" if len(text) > 24 else "")
    return "未命名会话"


class SessionStore:
    """一个对话会话的 JSON 存储；写入失败只记日志，不阻断聊天。"""

    def __init__(self, session_id=None, root=None):
        raw = str(session_id or "").strip()
        if not _SESSION_ID.fullmatch(raw):
            stamp = time.strftime("%Y%m%d-%H%M%S")
            raw = f"{stamp}-{uuid.uuid4().hex[:6]}"
        self.id = raw
        self.root = Path(root) if root else SESSION_ROOT
        self.path = self.root / f"{self.id}.json"
        self._lock = threading.Lock()
        loaded = _read(self.path)
        self.data = loaded if loaded else _defaults({
            "schema": SESSION_SCHEMA,
            "id": self.id,
            "created_at": _now(),
            "updated_at": _now(),
            "title": "新会话",
            "status": "new",
        }, self.id)

    @classmethod
    def create(cls, root=None):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        return cls(f"{stamp}-{uuid.uuid4().hex[:6]}", root=root)

    def _write(self):
        self.data["updated_at"] = _now()
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temporary.replace(self.path)
        except OSError as exc:
            logger.warning("会话记录写入失败：%s", exc)

    def update(self, **fields):
        with self._lock:
            for key, value in fields.items():
                if value is not None:
                    self.data[key] = value
            self._write()

    def event(self, kind, text, **extra):
        text = str(text or "").strip()
        if not text:
            return
        with self._lock:
            events = self.data.setdefault("events", [])
            events.append({"kind": kind, "text": text, "at": _now(), **extra})
            del events[:-_MAX_EVENTS]
            self._write()

    def set_upload_count(self, count):
        try:
            count = int(count or 0)
        except (TypeError, ValueError):
            return
        if count <= 0:
            return
        title = str(self.data.get("title") or "")
        fields = {"upload_count": count}
        if not title or title == "新会话" or re.fullmatch(r"\d+ 张图像", title):
            fields["title"] = f"{count} 张图像"
        self.update(**fields)

    def set_views(self, rows, upload_dir=None):
        views = [{
            "index": row.get("index"),
            "view": row.get("view"),
            "name": row.get("name"),
            "sha256": row.get("sha256"),
            "preview": row.get("preview"),
            "path": (str(Path(upload_dir) / row["view"])
                     if upload_dir and row.get("view") else None),
        } for row in rows or []]
        fields = {"views": views, "upload_count": len(views)}
        subject = str(self.data.get("subject") or "").strip()
        title = str(self.data.get("title") or "")
        if subject:
            fields["title"] = f"{subject} · {len(views)} 张" if views else subject
        elif not title or title == "新会话" or re.fullmatch(r"\d+ 张图像", title):
            fields["title"] = f"{len(views)} 张图像" if views else title
        self.update(**fields)

    def set_subject(self, subject):
        subject = str(subject or "").strip()
        if not subject:
            return
        count = len(self.data.get("views") or []) or int(self.data.get("upload_count") or 0)
        title = f"{subject} · {count} 张" if count else subject
        self.update(subject=subject, title=title)

    def add_run(self, case_root, subject=None):
        path = str(Path(case_root))
        with self._lock:
            runs = self.data.setdefault("runs", [])
            if any(row.get("case_root") == path for row in runs if isinstance(row, dict)):
                return
            runs.append({
                "case_root": path,
                "subject": subject or self.data.get("subject"),
                "started_at": _now(),
                "status": "running",
            })
            self._write()

    def finish_run(self, case_root, status):
        path = str(Path(case_root)) if case_root else ""
        with self._lock:
            changed = False
            for row in self.data.get("runs") or []:
                if isinstance(row, dict) and row.get("case_root") == path:
                    row["status"] = status
                    row["ended_at"] = _now()
                    changed = True
            if changed:
                self._write()

    @property
    def has_content(self):
        return _has_content(self.data)

    @property
    def title(self):
        return _display_title(self.data)

    @classmethod
    def load(cls, path, root=None):
        """读取历史会话；路径必须位于会话目录内。"""
        base = (Path(root) if root else SESSION_ROOT).resolve()
        target = Path(str(path))
        try:
            resolved = target.resolve()
            resolved.relative_to(base)
        except (OSError, ValueError) as exc:
            raise ValueError("会话路径不在记录目录内") from exc
        data = _read(resolved)
        if data is None:
            raise FileNotFoundError("会话记录不存在或格式不合法")
        data["path"] = str(resolved)
        data["title"] = _display_title(data)
        return data

    @classmethod
    def list_recent(cls, limit=8, exclude=(), root=None):
        """按更新时间倒序列出有内容的会话。"""
        base = Path(root) if root else SESSION_ROOT
        if not base.is_dir():
            return []
        excluded = {str(Path(item).resolve()) for item in exclude if item}
        rows = []
        for path in base.glob("*.json"):
            try:
                resolved = str(path.resolve())
            except OSError:
                continue
            if resolved in excluded:
                continue
            data = _read(path)
            if not data or not _has_content(data):
                continue
            rows.append({
                "path": resolved,
                "id": data.get("id") or path.stem,
                "title": _display_title(data),
                "subject": data.get("subject"),
                "status": data.get("status"),
                "updated_at": data.get("updated_at"),
                "created_at": data.get("created_at"),
                "views": data.get("views") or [],
                "upload_count": data.get("upload_count") or 0,
                "runs": data.get("runs") or [],
                "events": data.get("events") or [],
            })
        rows.sort(key=lambda row: to_timestamp(row.get("updated_at")), reverse=True)
        return rows[:limit]
