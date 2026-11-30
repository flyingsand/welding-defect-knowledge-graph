#!/usr/bin/env python3
"""Validate and slice a delivery-dataset NPZ/WAV pair for one camera frame."""

from __future__ import annotations

import argparse
import csv
import json
import wave
from pathlib import Path

import numpy as np


REQUIRED_FIELDS = (
    "camera_sequence_index", "camera_time_s", "daq_time_s", "current_A", "voltage_V",
    "audio_time_s", "audio_sample_rate_hz", "audio_sample_count",
)


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--signals", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--sequence-output", type=Path)
    parser.add_argument("--frame-position", type=int)
    parser.add_argument("--metadata-only", action="store_true")
    return parser.parse_args()


def finite_1d(source, name):
    values = np.asarray(source[name])
    if values.ndim != 1 or not len(values) or not np.all(np.isfinite(values)):
        raise ValueError(f"NPZ字段 {name} 必须是一维非空有限数值数组")
    return values.astype(np.float64, copy=False)


def load_inputs(signals_path, audio_path):
    with np.load(signals_path, allow_pickle=False) as source:
        missing = [name for name in REQUIRED_FIELDS if name not in source.files]
        if missing:
            raise ValueError(f"NPZ缺少字段: {', '.join(missing)}")
        values = {
            "camera_index": np.asarray(source["camera_sequence_index"], dtype=np.int64).copy(),
            "camera_time": finite_1d(source, "camera_time_s").copy(),
            "daq_time": finite_1d(source, "daq_time_s").copy(),
            "current": finite_1d(source, "current_A").copy(),
            "voltage": finite_1d(source, "voltage_V").copy(),
            "audio_time": finite_1d(source, "audio_time_s").copy(),
            "audio_rate": int(source["audio_sample_rate_hz"]),
            "audio_count": int(source["audio_sample_count"]),
        }
    if len(values["camera_index"]) != len(values["camera_time"]):
        raise ValueError("相机序号与时间数组长度不一致")
    if len(values["daq_time"]) != len(values["current"]) or len(values["current"]) != len(values["voltage"]):
        raise ValueError("DAQ时间、电流与电压数组长度不一致")
    for name in ("camera_time", "daq_time", "audio_time"):
        if np.any(np.diff(values[name]) < 0):
            raise ValueError(f"{name} 必须单调递增")
    with wave.open(str(audio_path), "rb") as stream:
        if stream.getnchannels() != 1 or stream.getsampwidth() != 2 or stream.getcomptype() != "NONE":
            raise ValueError("音频必须是单声道16位PCM WAV")
        rate = stream.getframerate()
        count = stream.getnframes()
        audio = np.frombuffer(stream.readframes(count), dtype="<i2").astype(np.float64) / 32768.0
    if rate != values["audio_rate"] or count != values["audio_count"] or len(values["audio_time"]) != count:
        raise ValueError("WAV与NPZ中的声音采样信息不一致")
    values["audio"] = audio
    return values


def metadata(values):
    window_half = 0.1
    runnable = np.flatnonzero(
        (values["camera_time"] - window_half >= values["daq_time"][0])
        & (values["camera_time"] + window_half <= values["daq_time"][-1])
        & (values["camera_time"] - window_half >= values["audio_time"][0])
        & (values["camera_time"] + window_half <= values["audio_time"][-1])
    )
    if not len(runnable):
        raise ValueError("没有可构造完整0.2秒多模态窗口的相机帧")
    return {
        "frame_count": len(values["camera_time"]),
        "duration_s": float(values["camera_time"][-1]),
        "daq_sample_rate_hz": 10_000,
        "audio_sample_rate_hz": values["audio_rate"],
        "first_runnable_position": int(runnable[0]),
        "last_runnable_position": int(runnable[-1]),
        "frames": [
            {"position": position, "frame_number": int(frame), "time_s": float(time_s)}
            for position, (frame, time_s) in enumerate(zip(values["camera_index"], values["camera_time"]))
        ],
    }


def extract_frame(values, position, sequence_output, window_seconds=0.2, target_rate=10_000):
    if position is None or position < 0 or position >= len(values["camera_time"]):
        raise ValueError("frame_position超出范围")
    if sequence_output is None:
        raise ValueError("缺少sequence-output")
    frame_number = int(values["camera_index"][position])
    frame_time = float(values["camera_time"][position])
    count = int(round(window_seconds * target_rate))
    target_time = frame_time - window_seconds / 2 + np.arange(count, dtype=np.float64) / target_rate
    if target_time[0] < values["daq_time"][0] or target_time[-1] > values["daq_time"][-1]:
        raise ValueError("当前图片的电流电压窗口超出数据范围")
    if target_time[0] < values["audio_time"][0] or target_time[-1] > values["audio_time"][-1]:
        raise ValueError("当前图片的声音窗口超出数据范围")
    current = np.interp(target_time, values["daq_time"], values["current"])
    voltage = np.interp(target_time, values["daq_time"], values["voltage"])
    sound = np.interp(target_time, values["audio_time"], values["audio"])
    sequence_output.parent.mkdir(parents=True, exist_ok=True)
    with sequence_output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("Current", "Voltage", "Sound"))
        writer.writerows((f"{i:.10g}", f"{v:.10g}", f"{s:.10g}") for i, v, s in zip(current, voltage, sound))
    preview = np.linspace(0, count - 1, 240).astype(int)
    return {
        "frame_number": frame_number, "frame_time_s": frame_time,
        "waveform": {
            "time_ms": [round(float((target_time[i] - frame_time) * 1000), 3) for i in preview],
            "current_A": [round(float(current[i]), 4) for i in preview],
            "voltage_V": [round(float(voltage[i]), 4) for i in preview],
            "sound": [round(float(sound[i]), 7) for i in preview],
        },
    }


def main():
    args = arguments()
    values = load_inputs(args.signals, args.audio)
    result = metadata(values) if args.metadata_only else extract_frame(values, args.frame_position, args.sequence_output)
    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
