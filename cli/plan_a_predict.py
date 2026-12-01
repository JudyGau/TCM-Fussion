"""对整张显微图运行 Plan A 的三个药材分类模型。

predict 从元信息读取架构、输入尺寸和类别顺序，对照 checkpoint 后严格加载。
main 接受三个模型目录，为每个模型输出完整 softmax 向量。

由 lib/workflow/adapters.py 作为独立进程调用。图像变换复用目标检测侧的评估预处理。
"""
import argparse
import json
from pathlib import Path

import torch
from PIL import Image
from torch import nn
from torchvision.models import resnet18, resnet50

from 目标检测.lib.cls_net import build_transforms


MODEL_FACTORIES = {"resnet18": resnet18, "resnet50": resnet50}


def predict(image_path, model_dirs):
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    classes = None
    image_size = None
    pixels = None
    predictions = []
    with torch.inference_mode():
        for directory in model_dirs:
            weight = directory / "best.pt"
            with (directory / "model_meta.json").open(encoding="utf-8-sig") as stream:
                metadata = json.load(stream)
            if not isinstance(metadata, dict):
                raise ValueError(f"{directory.name}: invalid model metadata")
            architecture = metadata.get("arch")
            if not isinstance(architecture, str) or architecture not in MODEL_FACTORIES:
                raise ValueError(f"{directory.name}: unsupported Plan A architecture: {architecture!r}")
            labels = metadata.get("classes")
            if (not isinstance(labels, list) or len(labels) < 8
                    or any(not isinstance(label, str) or not label.strip() for label in labels)
                    or len(set(labels)) != len(labels) or (classes is not None and labels != classes)):
                raise ValueError(f"{directory.name}: invalid or inconsistent class order")
            classes = labels
            size = metadata.get("imgsz")
            if (type(size) is not int or size <= 0
                    or (image_size is not None and size != image_size)):
                raise ValueError(f"{directory.name}: invalid or inconsistent input size: {size!r}")
            if image_size is None:
                image_size = size
                _, transform, mean, std = build_transforms(image_size, "letterbox")
            expected = {"arch": architecture, "imgsz": image_size, "input_mode": "letterbox",
                        "classes": classes, "mean": mean, "std": std}
            checkpoint = torch.load(weight, map_location="cpu", weights_only=True)
            if (metadata.get("checkpoint") != weight.name
                    or not isinstance(checkpoint, dict)
                    or any(metadata.get(key) != value or checkpoint.get(key) != value
                           for key, value in expected.items())):
                raise ValueError(f"{directory.name}: checkpoint and metadata disagree with Plan A inputs")
            if pixels is None:
                with Image.open(image_path) as image:
                    pixels = transform(image.convert("RGB")).unsqueeze(0).to(device)
            model = MODEL_FACTORIES[architecture](weights=None)
            model.fc = nn.Linear(model.fc.in_features, len(classes))
            model.load_state_dict(checkpoint["state_dict"], strict=True)
            model.to(device).eval()
            probabilities = torch.softmax(model(pixels).float(), dim=1)[0].tolist()
            predictions.append({"model_id": directory.name, "probabilities": probabilities})
            del model, checkpoint
    return {"classes": classes, "model_predictions": predictions}


def main():
    parser = argparse.ArgumentParser(description="Plan A herb image ensemble")
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--model-dir", required=True, action="append", type=Path)
    args = parser.parse_args()
    directories = [directory.resolve() for directory in args.model_dir]
    if len(directories) != 3 or len(set(directories)) != 3:
        parser.error("provide exactly three distinct model directories")
    print(json.dumps(predict(args.image, directories), ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
