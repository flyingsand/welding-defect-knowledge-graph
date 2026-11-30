"""Isolated subprocess adapter for the collaborator's multimodal v2 model."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
from copy import deepcopy
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_ROOT = PROJECT_ROOT / "model_adapter" / "multimodal_v2"
MODEL_ROOT = Path(os.getenv("MULTIMODAL_MODEL_ROOT", DEFAULT_MODEL_ROOT)).resolve()
MODEL_PYTHON = Path(os.getenv("MULTIMODAL_MODEL_PYTHON", MODEL_ROOT / ".venv/bin/python")).expanduser()
MODEL_TIMEOUT_SECONDS = int(os.getenv("MULTIMODAL_MODEL_TIMEOUT_SECONDS", "180"))
MAX_IMAGE_BYTES = int(os.getenv("MULTIMODAL_MAX_IMAGE_BYTES", str(20 * 1024 * 1024)))
MAX_SEQUENCE_BYTES = int(os.getenv("MULTIMODAL_MAX_SEQUENCE_BYTES", str(50 * 1024 * 1024)))
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
DETECTION_METHODS = {
    "fusion": {"label": "多模态融合", "description": "RF / SVM / KNN 验证权重融合"},
    "rf": {"label": "随机森林 RF", "description": "仅使用随机森林分类分数"},
    "svm": {"label": "支持向量机 SVM", "description": "仅使用支持向量机分类分数"},
    "knn": {"label": "近邻分类 KNN", "description": "仅使用 KNN 分类分数"},
    "image": {"label": "图像模型", "description": "仅使用 MobileNet 图像分类头"},
}

_inference_lock = threading.Lock()


class ModelInferenceError(RuntimeError):
    def __init__(self, code, message, status=500):
        super().__init__(message)
        self.code = code
        self.status = status


def select_detection_method(result, detection_method="fusion"):
    """Project one model run onto the score source selected by the operator."""
    method = str(detection_method or "fusion").strip().lower()
    if method not in DETECTION_METHODS:
        raise ModelInferenceError(
            "unsupported_detection_method",
            f"不支持的检测方法：{detection_method}",
            422,
        )

    selected = deepcopy(result)
    if method == "fusion":
        scores = selected.get("class_scores")
        semantics = selected.get("score_semantics")
    else:
        diagnostics = selected.get("diagnostics") or {}
        if method == "image":
            scores = diagnostics.get("image_model_scores")
            semantics = "MobileNet image classifier softmax score"
        else:
            scores = (diagnostics.get("base_model_scores") or {}).get(method.upper())
            semantics = f"{method.upper()} classifier predict_proba score"
        if not isinstance(scores, dict) or not scores:
            raise ModelInferenceError(
                "detection_method_scores_unavailable",
                f"当前模型输出不包含{DETECTION_METHODS[method]['label']}分数",
                422,
            )
        selected["class_scores"] = scores
        selected["predicted_label"] = max(scores, key=lambda name: float(scores[name]))
        selected["score_semantics"] = semantics

    selected["detection_method"] = method
    selected["detection_method_label"] = DETECTION_METHODS[method]["label"]
    return selected


def model_adapter_status():
    required = [
        MODEL_ROOT / "main.py",
        MODEL_ROOT / "continuous_worker.py",
        MODEL_ROOT / "config.json",
        MODEL_ROOT / "models/model_manifest.json",
        MODEL_ROOT / "models/best_image_model.pt",
        MODEL_ROOT / "models/model_RF.joblib",
        MODEL_ROOT / "models/model_SVM.joblib",
        MODEL_ROOT / "models/model_KNN.joblib",
        MODEL_PYTHON,
    ]
    missing = [str(path) for path in required if not path.is_file()]
    return {
        "ready": not missing,
        "adapter_version": "multimodal-welding-interface.v2",
        "execution": "isolated_subprocess",
        "model_root": str(MODEL_ROOT),
        "missing": missing,
    }


def run_model_inference(image_bytes, image_filename, sequence_bytes, sequence_filename):
    status = model_adapter_status()
    if not status["ready"]:
        raise ModelInferenceError("model_not_ready", "多模态模型运行环境不完整")
    image_suffix = Path(str(image_filename or "")).suffix.lower()
    if image_suffix not in IMAGE_SUFFIXES:
        raise ModelInferenceError("invalid_image_type", "图片格式不受支持", 422)
    if Path(str(sequence_filename or "")).suffix.lower() != ".csv":
        raise ModelInferenceError("invalid_sequence_type", "时序数据必须是 CSV 文件", 422)
    if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
        raise ModelInferenceError("invalid_image_size", "图片为空或超过大小限制", 422)
    if not sequence_bytes or len(sequence_bytes) > MAX_SEQUENCE_BYTES:
        raise ModelInferenceError("invalid_sequence_size", "CSV 为空或超过大小限制", 422)

    runtime_root = MODEL_ROOT / "runtime"
    runtime_root.mkdir(parents=True, exist_ok=True)
    request_dir = Path(tempfile.mkdtemp(prefix="request-", dir=runtime_root))
    try:
        image_path = request_dir / f"image{image_suffix}"
        sequence_path = request_dir / "sequence.csv"
        output_dir = request_dir / "output"
        image_path.write_bytes(image_bytes)
        sequence_path.write_bytes(sequence_bytes)
        command = [
            str(MODEL_PYTHON),
            str(MODEL_ROOT / "main.py"),
            "--image", image_path.relative_to(MODEL_ROOT).as_posix(),
            "--sequence", sequence_path.relative_to(MODEL_ROOT).as_posix(),
            "--output-dir", output_dir.relative_to(MODEL_ROOT).as_posix(),
        ]
        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "TMPDIR": os.environ.get("TMPDIR", "/private/tmp"),
            "PYTHONUNBUFFERED": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
        }
        with _inference_lock:
            try:
                completed = subprocess.run(
                    command,
                    cwd=MODEL_ROOT,
                    env=safe_env,
                    capture_output=True,
                    text=True,
                    timeout=MODEL_TIMEOUT_SECONDS,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ModelInferenceError("model_timeout", "模型推理超时", 504) from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "模型进程异常退出").strip().splitlines()[-1]
            raise ModelInferenceError("model_failed", f"模型推理失败：{detail}", 422)
        result_path = output_dir / "prediction.json"
        if not result_path.is_file():
            raise ModelInferenceError("missing_model_output", "模型没有生成 prediction.json")
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ModelInferenceError("invalid_model_output", "模型输出不是有效 JSON") from exc
        if not isinstance(result, dict) or not result.get("predicted_label") or not isinstance(result.get("class_scores"), dict):
            raise ModelInferenceError("invalid_model_output", "模型输出缺少类别或类别分数")
        result["model_version"] = "multimodal-v2-collaborator"
        result["class_schema_version"] = "legacy-five-class.v2"
        return result
    finally:
        shutil.rmtree(request_dir, ignore_errors=True)
