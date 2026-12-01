"""验证 Plan A 按 checkpoint 和元信息决定整图分辨率。

用轻量 PyTorch 模型检查 448 和 512 px 的实际输入形状，并验证混用尺寸时的错误。

通过 selftest 发现。需要可选的 Torch 和 torchvision 环境。
"""
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image


class PlanAPredictTests(unittest.TestCase):
    def test_worker_uses_declared_size_and_rejects_size_mismatches(self):
        if not importlib.util.find_spec("torch") or not importlib.util.find_spec("torchvision"):
            self.skipTest("此解释器缺少 Plan A 所需的 Torch 或 torchvision")
        import torch
        from torch import nn

        from TCM_Fusion.cli import plan_a_predict

        observed_shapes = []

        class SmallClassifier(nn.Module):
            def __init__(self, weights=None):
                super().__init__()
                self.fc = nn.Linear(3, 8)

            def forward(self, pixels):
                observed_shapes.append(tuple(pixels.shape))
                return self.fc(pixels.mean(dim=(2, 3)))

        with tempfile.TemporaryDirectory() as directory, patch.dict(
                plan_a_predict.MODEL_FACTORIES, {"resnet50": SmallClassifier}):
            root = Path(directory)
            image = root / "view.jpg"
            Image.new("RGB", (40, 25), "white").save(image)
            groups = {}
            for size in (448, 512):
                observed_shapes.clear()
                _, _, mean, std = plan_a_predict.build_transforms(size, "letterbox")
                metadata = {"arch": "resnet50", "imgsz": size, "input_mode": "letterbox",
                            "classes": [f"label_{i}" for i in range(8)], "mean": mean,
                            "std": std, "checkpoint": "best.pt"}
                groups[size] = [root / f"{size}_{seed}" for seed in range(3)]
                for model in groups[size]:
                    model.mkdir()
                    (model / "model_meta.json").write_text(json.dumps(metadata), encoding="utf-8")
                    torch.save({**metadata, "state_dict": SmallClassifier().state_dict()}, model / "best.pt")
                with self.subTest(size=size):
                    prediction = plan_a_predict.predict(image, groups[size])
                    self.assertEqual(observed_shapes, [(1, 3, size, size)] * 3)
                    self.assertEqual(len(prediction["model_predictions"]), 3)

            with self.assertRaisesRegex(ValueError, "inconsistent input size"):
                plan_a_predict.predict(image, [*groups[448][:2], groups[512][2]])
            shutil.copyfile(groups[448][0] / "best.pt", groups[512][0] / "best.pt")
            with self.assertRaisesRegex(ValueError, "checkpoint and metadata disagree"):
                plan_a_predict.predict(image, groups[512])
