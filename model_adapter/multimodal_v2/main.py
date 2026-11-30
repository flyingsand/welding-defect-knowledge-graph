"""Single-sample interface for the existing 12D-image + 23D-signal model."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import joblib
import numpy as np
from PIL import Image, ImageOps
import torch
from torch import nn
from torchvision import models


PROJECT_DIR = Path(__file__).resolve().parent
EPSILON = np.finfo(np.float64).eps
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
IMAGE_FEATURES = tuple(f"P{i:02d}" for i in range(1, 13))
CURRENT_FEATURES = (
    "current_A_rms", "current_A_mean", "current_A_peak_to_peak",
    "current_A_peak_factor_p2p_over_rms", "current_A_kurtosis",
)
VOLTAGE_FEATURES = (
    "voltage_V_rms", "voltage_V_mean", "voltage_V_peak_to_peak",
    "voltage_V_peak_factor_p2p_over_rms", "voltage_V_kurtosis",
)
SOUND_FEATURES = (
    "sound_zcr", "sound_energy_sum", "sound_std", "sound_rms", "sound_mean",
    "sound_waveform_factor", "sound_spectral_entropy_0_5000hz",
    "sound_F1_energy", "sound_F1_amplitude_std", "sound_F2_energy",
    "sound_F2_amplitude_std", "sound_F3_energy", "sound_F3_amplitude_std",
)
ALL_FEATURES = IMAGE_FEATURES + CURRENT_FEATURES + VOLTAGE_FEATURES + SOUND_FEATURES


class WeldingNet(nn.Module):
    def __init__(self, num_classes: int, feature_dim: int):
        super().__init__()
        backbone = models.mobilenet_v3_small(weights=None)
        self.features = backbone.features
        self.pool = nn.AdaptiveAvgPool2d(1)
        pooled_dim = backbone.classifier[0].in_features
        self.embedding = nn.Sequential(nn.Linear(pooled_dim, feature_dim), nn.Hardswish())
        self.classifier = nn.Linear(feature_dim, num_classes)

    def forward(self, images):
        pooled = self.pool(self.features(images)).flatten(1)
        embedding = self.embedding(pooled)
        return self.classifier(embedding), embedding


def parse_args():
    parser = argparse.ArgumentParser(description="输入一张焊接图像和一段 Current/Voltage/Sound 序列")
    parser.add_argument("--config", default="config.json", help="相对于项目目录的配置文件")
    parser.add_argument("--image", help="覆盖配置中的相对图像路径")
    parser.add_argument("--sequence", help="覆盖配置中的相对序列 CSV 路径")
    parser.add_argument("--output-dir", help="覆盖配置中的相对输出目录")
    return parser.parse_args()


def project_path(relative_value: str, field: str) -> Path:
    path = Path(relative_value)
    if path.is_absolute():
        raise ValueError(f"{field} 必须是相对于项目目录的路径: {relative_value}")
    resolved = (PROJECT_DIR / path).resolve()
    try:
        resolved.relative_to(PROJECT_DIR)
    except ValueError as exc:
        raise ValueError(f"{field} 不能离开项目目录: {relative_value}") from exc
    return resolved


def discover_inputs(input_dir: Path):
    if not input_dir.is_dir():
        raise FileNotFoundError(f"找不到输入目录: {input_dir.relative_to(PROJECT_DIR)}")
    files = [path for path in input_dir.iterdir() if path.is_file() and not path.name.startswith(".")]
    images = sorted(path for path in files if path.suffix.lower() in IMAGE_EXTENSIONS)
    sequences = sorted(path for path in files if path.suffix.lower() == ".csv")
    if len(images) == 1 and len(sequences) == 1:
        return images[0], sequences[0]
    matched = [(image, sequence) for image in images for sequence in sequences if image.stem == sequence.stem]
    if len(matched) == 1:
        return matched[0]
    image_names = [path.name for path in images]
    sequence_names = [path.name for path in sequences]
    raise ValueError(
        "input目录必须包含唯一的一张图片和一个CSV，或唯一的同名图片/CSV组合。"
        f" 当前图片={image_names}, CSV={sequence_names}"
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_file(path: Path, expected_hash: str, name: str):
    if not path.is_file():
        raise FileNotFoundError(f"缺少{name}: {path.relative_to(PROJECT_DIR)}")
    actual = sha256(path)
    if actual != expected_hash:
        raise ValueError(f"{name}文件哈希不匹配，拒绝推理")


def image_tensor(image_path: Path, size: int) -> torch.Tensor:
    with Image.open(image_path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image = ImageOps.contain(image, (size, size), Image.Resampling.BILINEAR)
    canvas = Image.new("RGB", (size, size), (0, 0, 0))
    canvas.paste(image, ((size - image.width) // 2, (size - image.height) // 2))
    values = np.asarray(canvas, dtype=np.float32) / 255.0
    values = np.transpose(values, (2, 0, 1))
    mean = np.asarray([0.485, 0.456, 0.406], dtype=np.float32)[:, None, None]
    std = np.asarray([0.229, 0.224, 0.225], dtype=np.float32)[:, None, None]
    return torch.from_numpy((values - mean) / std).unsqueeze(0)


def extract_image_features(image_path: Path, checkpoint_path: Path, expected_hash: str):
    verify_file(checkpoint_path, expected_hash, "图像模型")
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    if checkpoint.get("architecture") != "mobilenet_v3_small_bottleneck":
        raise ValueError("不支持的图像模型结构")
    feature_dim = int(checkpoint["config"]["feature_dim"])
    if feature_dim != len(IMAGE_FEATURES):
        raise ValueError(f"图像模型输出 {feature_dim} 维，接口要求 12 维")
    model = WeldingNet(len(checkpoint["classes"]), feature_dim)
    model.load_state_dict(checkpoint["state_dict"], strict=True)
    model.eval()
    tensor = image_tensor(image_path, int(checkpoint["config"]["image_size"]))
    with torch.inference_mode():
        logits, embedding = model(tensor)
        image_probability = logits.softmax(dim=1)[0].cpu().numpy()
    image_features = embedding[0].cpu().numpy().astype(np.float64)
    image_prediction = checkpoint["classes"][int(np.argmax(image_probability))]
    image_scores = {
        name: float(image_probability[index])
        for index, name in enumerate(checkpoint["classes"])
    }
    return image_features, image_prediction, image_scores


def read_sequence(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = tuple(reader.fieldnames or ())
        expected = ("Current", "Voltage", "Sound")
        missing = [name for name in expected if name not in fields]
        if missing:
            raise ValueError(f"序列 CSV 缺少列: {missing}; 需要 {list(expected)}")
        rows = list(reader)
    if len(rows) < 2:
        raise ValueError("序列 CSV 至少需要两行数据")
    channels = {}
    for name in expected:
        values = []
        for line_number, row in enumerate(rows, start=2):
            try:
                value = float(row[name])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"序列 CSV 第 {line_number} 行 {name} 不是数值") from exc
            if not math.isfinite(value):
                raise ValueError(f"序列 CSV 第 {line_number} 行 {name} 不是有限数值")
            values.append(value)
        channels[name] = np.asarray(values, dtype=np.float64)
    return channels


def kurtosis_non_excess(values: np.ndarray) -> float:
    centered = values - np.mean(values)
    second = float(np.mean(centered ** 2))
    if second <= EPSILON:
        return 0.0
    return float(np.mean(centered ** 4) / (second ** 2))


def electrical_features(values: np.ndarray, prefix: str):
    rms = float(np.sqrt(np.mean(values ** 2)))
    peak_to_peak = float(np.max(values) - np.min(values))
    return {
        f"{prefix}_rms": rms,
        f"{prefix}_mean": float(np.mean(values)),
        f"{prefix}_peak_to_peak": peak_to_peak,
        f"{prefix}_peak_factor_p2p_over_rms": peak_to_peak / rms if rms > EPSILON else 0.0,
        f"{prefix}_kurtosis": kurtosis_non_excess(values),
    }


def sound_features(values: np.ndarray, sample_rate: float):
    if sample_rate < 10000.0:
        raise ValueError("sound_sample_rate_hz 必须至少为 10000，模型特征包含 0-5000 Hz")
    rms = float(np.sqrt(np.mean(values ** 2)))
    mean_abs = float(np.mean(np.abs(values)))
    signs = np.signbit(values)
    frequencies = np.fft.rfftfreq(len(values), d=1.0 / sample_rate)
    magnitude = np.abs(np.fft.rfft(values))
    spectrum = magnitude[(frequencies >= 0.0) & (frequencies <= 5000.0)]
    spectrum_sum = float(np.sum(spectrum))
    if spectrum_sum > EPSILON:
        probabilities = spectrum / spectrum_sum
        entropy = float(-np.sum(probabilities * np.log(probabilities + np.finfo(np.float64).tiny)))
    else:
        entropy = 0.0
    result = {
        "sound_zcr": float(np.mean(signs[1:] != signs[:-1])),
        "sound_energy_sum": float(np.sum(values ** 2)),
        "sound_std": float(np.std(values)),
        "sound_rms": rms,
        "sound_mean": float(np.mean(values)),
        "sound_waveform_factor": rms / mean_abs if mean_abs > EPSILON else 0.0,
        "sound_spectral_entropy_0_5000hz": entropy,
    }
    for name, low, high in (("F1", 500.0, 2000.0), ("F2", 2000.0, 3500.0), ("F3", 3500.0, 5000.0)):
        band = magnitude[(frequencies >= low) & (frequencies < high)]
        result[f"sound_{name}_energy"] = float(np.sum(band ** 2))
        result[f"sound_{name}_amplitude_std"] = float(np.std(band)) if len(band) else 0.0
    return result


def extract_signal_features(sequence_path: Path, sample_rate: float, offset_mode: str):
    channels = read_sequence(sequence_path)
    sound = channels["Sound"].copy()
    if offset_mode == "first_sample":
        sound -= sound[0]
    elif offset_mode != "none":
        raise ValueError("sound_offset_mode 只能是 none 或 first_sample")
    result = {}
    result.update(electrical_features(channels["Current"], "current_A"))
    result.update(electrical_features(channels["Voltage"], "voltage_V"))
    result.update(sound_features(sound, sample_rate))
    return result, len(sound)


def model_classes(model):
    if hasattr(model, "classes_"):
        return list(model.classes_)
    return list(model.named_steps["classifier"].classes_)


def aligned_probabilities(model, features: np.ndarray, class_order):
    probabilities = model.predict_proba(features)
    result = np.zeros((len(features), len(class_order)), dtype=np.float64)
    for source_index, class_name in enumerate(model_classes(model)):
        result[:, class_order.index(class_name)] = probabilities[:, source_index]
    return result


def out_of_reference(features, reference):
    findings = []
    for name, value in features.items():
        bounds = reference.get(name)
        if bounds is None:
            continue
        if value < bounds["q01"] or value > bounds["q99"]:
            findings.append({
                "feature": name, "value": float(value),
                "training_q01": float(bounds["q01"]), "training_q99": float(bounds["q99"]),
            })
    return findings


def write_output(output_dir: Path, result):
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "prediction.json"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return json_path


def main():
    args = parse_args()
    config_path = project_path(args.config, "config")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if bool(args.image) != bool(args.sequence):
        raise ValueError("--image 和 --sequence 必须同时提供")
    if args.image:
        image_path = project_path(args.image, "image")
        sequence_path = project_path(args.sequence, "sequence")
    else:
        input_dir = project_path(config["input_dir"], "input_dir")
        image_path, sequence_path = discover_inputs(input_dir)
    output_dir = project_path(args.output_dir or config["output_dir"], "output_dir")
    if not image_path.is_file():
        raise FileNotFoundError(f"找不到输入图像: {image_path.relative_to(PROJECT_DIR)}")
    if not sequence_path.is_file():
        raise FileNotFoundError(f"找不到输入序列: {sequence_path.relative_to(PROJECT_DIR)}")

    manifest_path = project_path(config["model_manifest"], "model_manifest")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    class_order = tuple(manifest["class_order"])
    if tuple(manifest["feature_names"]) != ALL_FEATURES:
        raise ValueError("模型清单中的 35 个特征及顺序与接口不一致")

    image_model = project_path(manifest["files"]["image"]["path"], "image_model")
    image_values, image_prediction, image_scores = extract_image_features(
        image_path, image_model, manifest["files"]["image"]["sha256"]
    )
    signal_values, sequence_rows = extract_signal_features(
        sequence_path, float(config["sound_sample_rate_hz"]), config["sound_offset_mode"]
    )
    feature_values = {name: float(value) for name, value in zip(IMAGE_FEATURES, image_values)}
    feature_values.update(signal_values)
    feature_vector = np.asarray([[feature_values[name] for name in ALL_FEATURES]], dtype=np.float64)

    weighted_scores = np.zeros((1, len(class_order)), dtype=np.float64)
    model_predictions = {}
    base_model_scores = {}
    for model_name in ("RF", "SVM", "KNN"):
        info = manifest["files"][model_name]
        model_path = project_path(info["path"], f"model_{model_name}")
        verify_file(model_path, info["sha256"], f"{model_name} 模型")
        model = joblib.load(model_path)
        probability = aligned_probabilities(model, feature_vector, class_order)
        weighted_scores += float(manifest["validation_weights"][model_name]) * probability
        model_predictions[model_name] = class_order[int(np.argmax(probability[0]))]
        base_model_scores[model_name] = {
            name: float(probability[0, index])
            for index, name in enumerate(class_order)
        }

    weight_sum = float(sum(manifest["validation_weights"].values()))
    normalized_scores = weighted_scores[0] / weight_sum
    normal_index = class_order.index(manifest["normal_label"])
    defect_indices = [i for i in range(len(class_order)) if i != normal_index]
    best_defect_index = max(defect_indices, key=lambda i: weighted_scores[0, i])
    predicted_label = manifest["normal_label"]
    if weighted_scores[0, best_defect_index] >= float(manifest["dd_threshold"]):
        predicted_label = class_order[best_defect_index]

    reference_findings = out_of_reference(feature_values, manifest["training_reference_q01_q99"])
    warnings = list(manifest["limitations"])
    if sequence_rows != int(manifest["training_signal_window"]["new_interface_expected_rows"]):
        warnings.append(
            f"输入序列为 {sequence_rows} 行；接口数据规范预期 "
            f"{manifest['training_signal_window']['new_interface_expected_rows']} 行。"
        )
    if reference_findings:
        warnings.append(
            f"共有 {len(reference_findings)}/35 个输入特征落在训练数据 1%-99% 参考范围之外，"
            "当前分数可能是分布外外推。"
        )

    result = {
        "predicted_label": predicted_label,
        "class_scores": {name: float(normalized_scores[i]) for i, name in enumerate(class_order)},
        "score_semantics": "RF/SVM/KNN validation-weighted normalized score; not a calibrated probability",
        "input": {
            "image": image_path.relative_to(PROJECT_DIR).as_posix(),
            "sequence": sequence_path.relative_to(PROJECT_DIR).as_posix(),
            "sequence_rows": sequence_rows,
            "sound_sample_rate_hz": float(config["sound_sample_rate_hz"]),
            "sound_offset_mode": config["sound_offset_mode"],
        },
        "diagnostics": {
            "image_model_prediction": image_prediction,
            "image_model_scores": image_scores,
            "base_model_predictions": model_predictions,
            "base_model_scores": base_model_scores,
            "features_outside_training_q01_q99": reference_findings,
            "warnings": warnings,
        },
    }
    json_path = write_output(output_dir, result)

    print(f"预测类别: {predicted_label}\n")
    print("| 类别 | 分数 |")
    print("|---|---:|")
    for class_name, score in result["class_scores"].items():
        print(f"| {class_name} | {score:.6f} |")
    print(f"\n结果文件: {json_path.relative_to(PROJECT_DIR)}")


if __name__ == "__main__":
    main()
