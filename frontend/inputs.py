"""上传校验与样品源目录准备。

前端接收图片后复制为中性名 ``view_01.jpg`` 等，并写出与后端 ``multi-view``
入口一致的 ``input_proof.json``。后端会再次校验路径、SHA256 与重复性，
因此这里提前给出可读错误，避免创建无效 case。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

SUPPORTED_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
_PREVIEW_SUFFIXES = {".tif", ".tiff"}
_PREVIEW_MAX_SIDE = 1600
_CASE_TAG = re.compile(r"[A-Za-z0-9\u3400-\u9fff]+(?:-[A-Za-z0-9\u3400-\u9fff]+)*")
MAX_TAG_LENGTH = 16
# 用户常把提示语一起抄进输入，例如“样品代号：S05”。只在开头剥离这些标签词。
_LABEL_PREFIXES = ("样品代号", "测试对象", "测试目的", "目的")
_TRIM_CHARS = " \t\r\n：:，,。.；;、'\"“”‘’【】[]（）()"


class InputError(ValueError):
    """上传内容不满足后端入口要求。"""


def file_hash(path, chunk_size=1 << 20):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(chunk_size), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_selection(names):
    """校验文件名列表；返回错误文本列表，空列表表示通过。"""
    errors = []
    if not names:
        errors.append("至少需要 1 张图片")
    for name in names:
        suffix = Path(str(name)).suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            errors.append(f"不支持的图像格式：{name}（可用 jpg/png/tif/bmp）")
    return errors


def normalize_tag(value):
    """把用户输入归一成短标签。

    容错常见写法：前后空白与标点、把提示语一起输入（“样品代号：S05”）。
    只在开头出现已知标签词时剥离，不做更宽泛的猜测，避免误改合法代号。
    """
    text = str(value or "").strip(_TRIM_CHARS)
    for prefix in _LABEL_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix):].lstrip(_TRIM_CHARS)
            break
    return text.strip(_TRIM_CHARS)


def validate_tag(label, value):
    """与后端 ``_validate_case_tag`` 一致：1-16 位中文、字母、数字或单个连字符。"""
    text = normalize_tag(value)
    if not text or len(text) > MAX_TAG_LENGTH or not _CASE_TAG.fullmatch(text):
        return f"{label}须为 1-{MAX_TAG_LENGTH} 位中文、字母、数字或单个连字符组成的短标签"
    return None


def _write_preview(source, destination):
    """浏览器不能直接显示 TIFF；生成 PNG 预览，后端输入仍保留原文件。"""
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001 - 缺少 Pillow 时退回只显示文件名
        return None
    try:
        with Image.open(source) as image:
            image.seek(0)
            frame = image.convert("RGB")
            frame.thumbnail((_PREVIEW_MAX_SIDE, _PREVIEW_MAX_SIDE))
            frame.save(destination, format="PNG")
        return destination
    except Exception:  # noqa: BLE001 - 预览失败不应阻断上传
        return None


def stage_uploads(sources, target_dir):
    """复制图片到 ``target_dir`` 并写清单。

    ``sources`` 为 ``[(原文件名, 源路径)]``，按顺序生成 ``view_01``、``view_02``。
    重复内容在复制前拒绝，避免生成后端必然失败的 case。
    """
    rows = []
    hashes = {}
    for name, path in sources:
        suffix = Path(str(name)).suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            raise InputError(f"不支持的图像格式：{name}")
        digest = file_hash(path)
        if digest in hashes:
            raise InputError(f"图片内容重复：{name} 与 {hashes[digest]} 相同")
        hashes[digest] = name
        rows.append({"name": name, "source": Path(path), "suffix": suffix, "sha256": digest})
    if not rows:
        raise InputError("至少需要 1 张图片")

    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=False)
    manifest = []
    previews = {}
    for index, row in enumerate(rows, 1):
        destination = target / f"view_{index:02d}{row['suffix']}"
        shutil.copyfile(row["source"], destination)
        if file_hash(destination) != row["sha256"]:
            raise InputError(f"复制期间原图内容发生变化：{row['name']}")
        if row["suffix"] in _PREVIEW_SUFFIXES:
            preview = _write_preview(destination, target / f"view_{index:02d}_preview.png")
            previews[destination.name] = str(preview) if preview else None
        manifest.append({"view": destination.name, "sha256": row["sha256"]})
    payload = {
        "views": manifest,
        "reference_excluded_from_agent": True,
        "previous_visual_artifacts_reused": False,
        "a_cache_reused": False,
        "same_physical_specimen_verified": False,
    }
    with (target / "input_proof.json").open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
    return [{"index": index, "view": row["view"], "sha256": row["sha256"], "name": source["name"],
             "preview": previews.get(row["view"])}
            for index, (row, source) in enumerate(zip(manifest, rows), 1)]
