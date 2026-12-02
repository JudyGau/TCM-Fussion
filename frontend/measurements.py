# -*- coding: utf-8 -*-
"""测量结果汇总与展示叠加图。

后端把测量输入（掩码）写在 ``auto_measure/delivery``，数值结果写在
``auto_measure/measurement/result_measurements.jsonl``。前端只读这两处，
在 ``frontend_runtime/overlays`` 生成仅用于界面的叠加图，不回写 case 产物。
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

# 展示用叠加图目录；位于 .gitignore 覆盖的 frontend_runtime 下。
OVERLAY_ROOT = Path(__file__).resolve().parents[1] / "frontend_runtime" / "overlays"


def _manifest_crops(delivery):
    """``instance_id`` → ``{crop_id, mask_name, feature}``；manifest 可能分多份。"""
    mapping = {}
    if not delivery.is_dir():
        return mapping
    for path in sorted(delivery.glob("*__measure_manifest.csv")):
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                for raw in csv.DictReader(stream):
                    instance_id = str(raw.get("instance_id") or "").strip()
                    if not instance_id:
                        continue
                    mapping[instance_id] = {
                        "crop_id": str(raw.get("crop_id") or "").strip(),
                        "mask_name": str(raw.get("inst_mask") or "").strip(),
                        "feature": str(raw.get("feature_id") or "").strip(),
                    }
        except (OSError, csv.Error):
            continue
    return mapping


def _jsonl(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            rows.append(data)
    return rows


def collect(run_dir):
    """汇总 ``workflow/ops/*/auto_measure`` 下的逐实例测量记录。"""
    ops_root = Path(run_dir) / "workflow" / "ops"
    if not ops_root.is_dir():
        return []
    rows = []
    for operation in sorted((p for p in ops_root.iterdir() if p.is_dir()), key=lambda p: p.name):
        result_path = operation / "auto_measure" / "measurement" / "result_measurements.jsonl"
        if not result_path.is_file():
            continue
        delivery = operation / "auto_measure" / "delivery"
        crops = _manifest_crops(delivery)
        for record in _jsonl(result_path):
            instance_id = record.get("instance_id")
            if instance_id is None:
                continue
            mapping = crops.get(str(instance_id), {})
            crop_id = mapping.get("crop_id")
            mask_name = mapping.get("mask_name")
            rows.append({
                "operation": operation.name,
                "instance_id": instance_id,
                "instance_label": crop_id or str(instance_id),
                "feature": record.get("feature") or mapping.get("feature"),
                "primary_dimension": record.get("primary_dimension"),
                "primary_value_um": record.get("primary_value_um"),
                "feret_max_um": record.get("feret_max_um"),
                "feret_min_um": record.get("feret_min_um"),
                "area_um2": record.get("area_um2"),
                "perimeter_um": record.get("perimeter_um"),
                "skeleton_len_um": record.get("skeleton_len_um"),
                "mean_width_um": record.get("mean_width_um"),
                "circularity": record.get("circularity"),
                "solidity": record.get("solidity"),
                "px_per_um": record.get("calibration_px_per_um"),
                "calibration_status": record.get("calibration_status"),
                "feret_p1_px": record.get("feret_p1_px"),
                "feret_p2_px": record.get("feret_p2_px"),
                "crop_id": crop_id,
                "crop_path": str(delivery / "crops" / f"{crop_id}.png") if crop_id else None,
                "mask_path": str(delivery / mask_name) if mask_name else None,
            })
    return rows


def _label(image, text, y=28):
    import cv2

    cv2.putText(image, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(image, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)


def render_overlay(run_dir, row):
    """生成“原图 + 掩码轮廓 + feret 线 + 主尺寸”的展示图；失败返回 ``None``。"""
    crop_path, mask_path = row.get("crop_path"), row.get("mask_path")
    if not crop_path or not mask_path:
        return None
    crop_file, mask_file = Path(crop_path), Path(mask_path)
    if not crop_file.is_file() or not mask_file.is_file():
        return None
    target = OVERLAY_ROOT / Path(run_dir).name / f"v2__{row['operation']}__{row['instance_id']}.png"
    try:
        if target.is_file() and target.stat().st_mtime >= max(crop_file.stat().st_mtime,
                                                              mask_file.stat().st_mtime):
            return target
    except OSError:
        return None
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001 - 缺少绘图依赖时只展示表格，不影响主流程
        return None
    try:
        crop = cv2.imread(str(crop_file), cv2.IMREAD_COLOR)
        mask = cv2.imread(str(mask_file), cv2.IMREAD_GRAYSCALE)
        if crop is None or mask is None:
            return None
        if mask.shape[:2] != crop.shape[:2]:
            mask = cv2.resize(mask, (crop.shape[1], crop.shape[0]), interpolation=cv2.INTER_NEAREST)
        binary = (mask > 127).astype(np.uint8) * 255
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(crop, contours, -1, (0, 200, 0), 2)
        first, second = row.get("feret_p1_px"), row.get("feret_p2_px")
        if (isinstance(first, (list, tuple)) and len(first) >= 2
                and isinstance(second, (list, tuple)) and len(second) >= 2):
            point_a = (int(round(float(first[0]))), int(round(float(first[1]))))
            point_b = (int(round(float(second[0]))), int(round(float(second[1]))))
            cv2.line(crop, point_a, point_b, (0, 0, 255), 2)
            for point in (point_a, point_b):
                cv2.circle(crop, point, 4, (0, 0, 255), -1)
        value = row.get("feret_max_um")
        if isinstance(value, (int, float)):
            text = f"feret_max {value:.1f} um"
            area = row.get("area_um2")
            if isinstance(area, (int, float)):
                text += f" | area {area:.1f} um2"
            _label(crop, text)
        primary = row.get("primary_dimension")
        primary_value = row.get("primary_value_um")
        if (primary and primary != "feret_max_um"
                and isinstance(primary_value, (int, float))):
            _label(crop, f"{primary.removesuffix('_um')} {primary_value:.1f} um", y=56)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not cv2.imwrite(str(target), crop):
            return None
        return target
    except Exception:  # noqa: BLE001 - 渲染失败只丢弃该展示图
        return None
