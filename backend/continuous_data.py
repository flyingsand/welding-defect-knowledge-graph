"""Continuous-record registry backed by the isolated model environment."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from model_inference import MODEL_PYTHON, MODEL_ROOT, MODEL_TIMEOUT_SECONDS


class ContinuousDataError(ValueError):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code = code
        self.status = status


class ContinuousRecord:
    def __init__(self, session_id: str, root: Path, metadata: dict):
        self.session_id = session_id
        self.root = root
        self.metadata = metadata
        self._lock = threading.Lock()

    def frame_input(self, position: int):
        request_dir = Path(tempfile.mkdtemp(prefix="frame-", dir=self.root))
        csv_path = request_dir / "sequence.csv"
        json_path = request_dir / "frame.json"
        try:
            with self._lock:
                _run_worker([
                    "--signals", str(self.root / "signals.npz"),
                    "--audio", str(self.root / "audio.wav"),
                    "--frame-position", str(position),
                    "--sequence-output", str(csv_path),
                    "--json-output", str(json_path),
                ])
            if not csv_path.is_file() or not json_path.is_file():
                raise ContinuousDataError("continuous_worker_failed", "连续数据处理没有生成结果")
            result = json.loads(json_path.read_text(encoding="utf-8"))
            result["sequence_bytes"] = csv_path.read_bytes()
            return result
        except (OSError, json.JSONDecodeError) as exc:
            raise ContinuousDataError("continuous_worker_failed", "无法读取连续数据处理结果") from exc
        finally:
            shutil.rmtree(request_dir, ignore_errors=True)


def _run_worker(arguments):
    command = [str(MODEL_PYTHON), str(MODEL_ROOT / "continuous_worker.py"), *arguments]
    safe_env = {
        "PATH": os.environ.get("PATH", ""),
        "TMPDIR": os.environ.get("TMPDIR", "/private/tmp"),
        "PYTHONUNBUFFERED": "1",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
    }
    try:
        completed = subprocess.run(
            command, cwd=MODEL_ROOT, env=safe_env, capture_output=True, text=True,
            timeout=MODEL_TIMEOUT_SECONDS, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ContinuousDataError("continuous_worker_timeout", "连续数据处理超时", 504) from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "连续数据处理失败").strip().splitlines()[-1]
        raise ContinuousDataError("continuous_worker_failed", detail)


class ContinuousRecordRegistry:
    def __init__(self):
        self.root = MODEL_ROOT / "runtime" / "continuous"
        self._records = {}
        self._lock = threading.RLock()

    def create(self, signals_bytes, audio_bytes):
        if not signals_bytes or not audio_bytes:
            raise ContinuousDataError("empty_continuous_input", "NPZ或WAV为空")
        session_id = uuid.uuid4().hex
        record_root = self.root / session_id
        record_root.mkdir(parents=True, exist_ok=False)
        try:
            (record_root / "signals.npz").write_bytes(signals_bytes)
            (record_root / "audio.wav").write_bytes(audio_bytes)
            metadata_path = record_root / "metadata.json"
            _run_worker([
                "--signals", str(record_root / "signals.npz"),
                "--audio", str(record_root / "audio.wav"),
                "--metadata-only", "--json-output", str(metadata_path),
            ])
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["continuous_session_id"] = session_id
            record = ContinuousRecord(session_id, record_root, metadata)
            with self._lock:
                self._records[session_id] = record
            return metadata
        except ContinuousDataError:
            shutil.rmtree(record_root, ignore_errors=True)
            raise
        except (OSError, json.JSONDecodeError) as exc:
            shutil.rmtree(record_root, ignore_errors=True)
            raise ContinuousDataError("continuous_worker_failed", "无法建立连续数据会话") from exc

    def get(self, session_id):
        with self._lock:
            record = self._records.get(str(session_id))
        if record is None:
            raise ContinuousDataError("continuous_session_not_found", "连续数据会话不存在", 404)
        return record

    def close(self, session_id):
        with self._lock:
            record = self._records.pop(str(session_id), None)
        if record is None:
            return False
        shutil.rmtree(record.root, ignore_errors=True)
        return True


continuous_records = ContinuousRecordRegistry()
