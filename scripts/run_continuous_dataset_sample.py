#!/usr/bin/env python3
"""Run consecutive, time-aligned dataset frames through the real v2 model.

The delivery dataset stores camera, DAQ, and audio on one relative timeline.
For each selected camera frame this script builds a centered 0.2 second input:

* current and voltage are sampled on the model interface's 10 kHz grid;
* 36,621 Hz PCM audio is normalized and resampled onto the same grid;
* the corresponding camera PNG is passed to the collaborator model.

Optionally, predictions are submitted to the running diagnosis API so the
configured consecutive-frame trigger and graph-backed diagnosis are exercised.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.model_inference import run_model_inference  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="用交付数据集中的连续帧测试多模态模型与诊断触发"
    )
    parser.add_argument("record_dir", type=Path, help="包含相机图片、音频.wav、电流电压.npz的记录目录")
    parser.add_argument("--center-time", type=float, required=True, help="连续帧中心时间，单位秒")
    parser.add_argument("--frames", type=int, default=5, help="连续帧数量，默认5")
    parser.add_argument("--window-seconds", type=float, default=0.2, help="每帧信号窗口长度，默认0.2秒")
    parser.add_argument("--output", type=Path, help="保存完整JSON结果")
    parser.add_argument("--api-base", help="可选，例如 http://127.0.0.1:5001")
    parser.add_argument("--project-id", default="interactive-checker-demo")
    return parser.parse_args()


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as stream:
        if stream.getnchannels() != 1 or stream.getsampwidth() != 2:
            raise ValueError("当前仅支持单声道16位PCM WAV")
        sample_rate = stream.getframerate()
        values = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
    return values.astype(np.float64) / 32768.0, sample_rate


def selected_positions(camera_time: np.ndarray, center_time: float, count: int) -> list[int]:
    if count < 1:
        raise ValueError("--frames 必须为正整数")
    center = int(np.argmin(np.abs(camera_time - center_time)))
    start = center - (count - 1) // 2
    end = start + count
    if start < 0 or end > len(camera_time):
        raise ValueError("指定时间附近没有足够的连续帧")
    return list(range(start, end))


def build_sequence_csv(
    frame_time: float,
    window_seconds: float,
    daq_time: np.ndarray,
    current: np.ndarray,
    voltage: np.ndarray,
    audio_time: np.ndarray,
    audio: np.ndarray,
    target_rate: int = 10_000,
) -> bytes:
    count = int(round(window_seconds * target_rate))
    if count < 2:
        raise ValueError("信号窗口至少需要两个采样点")
    start = frame_time - window_seconds / 2.0
    target_time = start + np.arange(count, dtype=np.float64) / target_rate
    if target_time[0] < daq_time[0] or target_time[-1] > daq_time[-1]:
        raise ValueError(f"{frame_time:.6f}s 帧的电流电压窗口超出数据范围")
    if target_time[0] < audio_time[0] or target_time[-1] > audio_time[-1]:
        raise ValueError(f"{frame_time:.6f}s 帧的声音窗口超出数据范围")

    rows = zip(
        np.interp(target_time, daq_time, current),
        np.interp(target_time, daq_time, voltage),
        np.interp(target_time, audio_time, audio),
    )
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(("Current", "Voltage", "Sound"))
    writer.writerows((f"{i:.10g}", f"{v:.10g}", f"{s:.10g}") for i, v, s in rows)
    return buffer.getvalue().encode("utf-8")


def invalid_audio_batches(data, start: float, end: float) -> list[int]:
    required = {"audio_batch_valid", "audio_batch_start_sample", "audio_batch_end_sample", "audio_time_s"}
    if not required.issubset(data.files):
        return []
    audio_time = data["audio_time_s"]
    first = int(np.searchsorted(audio_time, start, side="left"))
    last = int(np.searchsorted(audio_time, end, side="right"))
    batch_start = data["audio_batch_start_sample"]
    batch_end = data["audio_batch_end_sample"]
    valid = data["audio_batch_valid"]
    overlaps = (batch_end > first) & (batch_start < last) & (~valid)
    return np.flatnonzero(overlaps).astype(int).tolist()


def post_json(url: str, payload: dict) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"诊断API返回 HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接诊断API: {exc.reason}") from exc


def submit_to_diagnosis_api(api_base: str, project_id: str, predictions: list[dict]) -> dict:
    base = api_base.rstrip("/")
    session_id = f"dataset-{uuid.uuid4().hex[:12]}"
    session = post_json(
        f"{base}/api/projects/{project_id}/diagnosis/sessions",
        {
            "session_id": session_id,
            "context": {"source": "continuous_delivery_dataset"},
        },
    )
    frames = []
    for item in predictions:
        frames.append(
            post_json(
                f"{base}/api/projects/{project_id}/diagnosis/sessions/{session_id}/frames",
                {"frame_id": item["frame_id"], "prediction": item["prediction"]},
            )
        )
    return {"session": session, "frames": frames}


def main() -> None:
    args = parse_args()
    record_dir = args.record_dir.expanduser().resolve()
    npz_path = record_dir / "电流电压.npz"
    wav_path = record_dir / "音频.wav"
    frames_dir = record_dir / "相机图片"
    for path in (npz_path, wav_path, frames_dir):
        if not path.exists():
            raise FileNotFoundError(path)

    audio, wav_rate = read_wav(wav_path)
    predictions = []
    with np.load(npz_path, allow_pickle=False) as data:
        npz_rate = int(data["audio_sample_rate_hz"])
        if wav_rate != npz_rate or len(audio) != int(data["audio_sample_count"]):
            raise ValueError("WAV与NPZ中的声音采样信息不一致")
        camera_time = data["camera_time_s"]
        camera_index = data["camera_sequence_index"]
        positions = selected_positions(camera_time, args.center_time, args.frames)
        for position in positions:
            frame_number = int(camera_index[position])
            frame_time = float(camera_time[position])
            window_start = frame_time - args.window_seconds / 2.0
            window_end = frame_time + args.window_seconds / 2.0
            bad_batches = invalid_audio_batches(data, window_start, window_end)
            if bad_batches:
                raise ValueError(f"帧{frame_number}的声音窗口覆盖无效批次: {bad_batches}")
            image_path = frames_dir / f"frame_{frame_number:06d}.png"
            sequence = build_sequence_csv(
                frame_time,
                args.window_seconds,
                data["daq_time_s"],
                data["current_A"],
                data["voltage_V"],
                data["audio_time_s"],
                audio,
            )
            prediction = run_model_inference(
                image_path.read_bytes(), image_path.name, sequence, f"frame_{frame_number:06d}.csv"
            )
            predictions.append(
                {
                    "frame_id": f"frame_{frame_number:06d}",
                    "frame_number": frame_number,
                    "frame_time_s": frame_time,
                    "window_s": [window_start, window_end],
                    "prediction": prediction,
                }
            )
            score = prediction["class_scores"][prediction["predicted_label"]]
            outside = len(prediction["diagnostics"]["features_outside_training_q01_q99"])
            print(
                f"{frame_number:06d}  t={frame_time:.6f}s  "
                f"{prediction['predicted_label']}  score={score:.6f}  OOD={outside}/35",
                flush=True,
            )

    result = {
        "record_dir": str(record_dir),
        "center_time_s": args.center_time,
        "window_seconds": args.window_seconds,
        "signal_rows_per_frame": int(round(args.window_seconds * 10_000)),
        "source_audio_sample_rate_hz": wav_rate,
        "model_audio_sample_rate_hz": 10_000,
        "predictions": predictions,
    }
    if args.api_base:
        try:
            result["diagnosis_api"] = submit_to_diagnosis_api(
                args.api_base, args.project_id, predictions
            )
            triggered = [item for item in result["diagnosis_api"]["frames"] if item.get("new_event")]
            print(f"诊断触发次数: {len(triggered)}")
            if triggered:
                print(f"触发帧: {triggered[0]['frame_id']}")
        except RuntimeError as exc:
            result["diagnosis_api_error"] = str(exc)
            print(f"诊断API提交失败: {exc}")

    if args.output:
        output = args.output.expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"完整结果: {output}")


if __name__ == "__main__":
    main()
