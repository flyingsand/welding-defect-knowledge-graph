"""Stateful classification aggregation for the diagnostic MVP.

The classifier remains an external provider.  This module only normalizes its
result, groups consecutive image classifications into a defect event, and
keeps the current session state in memory.
"""

from __future__ import annotations

import math
import threading
import uuid
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone


CATEGORY_ALIASES = {
    "NORMAL": "NORMAL",
    "正常": "NORMAL",
    "POROSITY": "POROSITY",
    "气孔": "POROSITY",
    "BURN_THROUGH": "BURN_THROUGH",
    "烧穿": "BURN_THROUGH",
    "焊漏": "BURN_THROUGH",
    "WELD_MISALIGNMENT": "WELD_MISALIGNMENT",
    "焊偏": "WELD_MISALIGNMENT",
    "偏焊": "WELD_MISALIGNMENT",
    "LACK_OF_FUSION": "LACK_OF_FUSION",
    "未熔合": "LACK_OF_FUSION",
    "未融合": "LACK_OF_FUSION",
    "INCOMPLETE_PENETRATION": "INCOMPLETE_PENETRATION",
    "未焊透": "INCOMPLETE_PENETRATION",
}

DIAGNOSABLE_CATEGORIES = {
    "POROSITY",
    "BURN_THROUGH",
    "WELD_MISALIGNMENT",
    "LACK_OF_FUSION",
    "INCOMPLETE_PENETRATION",
}


class DiagnosisInputError(ValueError):
    def __init__(self, code: str, message: str, field_name: str | None = None):
        super().__init__(message)
        self.code = code
        self.field_name = field_name


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _category(value, field_name="predicted_label"):
    label = str(value or "").strip()
    category = CATEGORY_ALIASES.get(label) or CATEGORY_ALIASES.get(label.upper())
    if not category:
        raise DiagnosisInputError(
            "unsupported_class",
            f"不支持的模型类别：{label or '<empty>'}",
            field_name,
        )
    return category


def normalize_classification(payload):
    """Normalize the current v2 prediction JSON or the future standard DTO."""
    if not isinstance(payload, dict):
        raise DiagnosisInputError("invalid_prediction", "prediction 必须是对象", "prediction")
    raw_label = payload.get("predicted_class", payload.get("predicted_label"))
    category = _category(raw_label)
    raw_scores = payload.get("class_scores")
    if not isinstance(raw_scores, dict) or not raw_scores:
        raise DiagnosisInputError("missing_class_scores", "class_scores 必须是非空对象", "class_scores")

    scores = {}
    for raw_name, raw_value in raw_scores.items():
        mapped = _category(raw_name, f"class_scores.{raw_name}")
        try:
            value = float(raw_value)
        except (TypeError, ValueError) as exc:
            raise DiagnosisInputError(
                "invalid_class_score", f"类别 {raw_name} 的分数不是数值", f"class_scores.{raw_name}"
            ) from exc
        if not math.isfinite(value) or value < 0 or value > 1:
            raise DiagnosisInputError(
                "invalid_class_score", f"类别 {raw_name} 的分数必须在 0 到 1 之间", f"class_scores.{raw_name}"
            )
        if mapped in scores:
            raise DiagnosisInputError(
                "duplicate_class", f"多个类别名称映射到了 {mapped}", f"class_scores.{raw_name}"
            )
        scores[mapped] = value

    if category not in scores:
        raise DiagnosisInputError(
            "missing_predicted_score", "class_scores 缺少预测类别对应的分数", "class_scores"
        )
    return {
        "category": category,
        "raw_label": str(raw_label),
        "score": scores[category],
        "class_scores": scores,
        "score_semantics": str(payload.get("score_semantics") or "uncalibrated_class_score"),
        "model_version": payload.get("model_version"),
        "class_schema_version": payload.get("class_schema_version"),
        "quality_flags": list(payload.get("quality_flags") or []),
        "diagnosable": category in DIAGNOSABLE_CATEGORIES,
    }


@dataclass
class DiagnosisPolicy:
    consecutive_anomaly_images: int = 5
    recovery_normal_images: int = 3
    minimum_class_score: float = 0.0

    @classmethod
    def from_payload(cls, payload, defaults=None):
        values = deepcopy(defaults.__dict__ if defaults else cls().__dict__)
        if payload is None:
            return cls(**values)
        if not isinstance(payload, dict):
            raise DiagnosisInputError("invalid_policy", "policy 必须是对象", "policy")
        for key in values:
            if key in payload:
                values[key] = payload[key]
        for key in ("consecutive_anomaly_images", "recovery_normal_images"):
            value = values[key]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise DiagnosisInputError("invalid_policy", f"{key} 必须是正整数", f"policy.{key}")
        try:
            values["minimum_class_score"] = float(values["minimum_class_score"])
        except (TypeError, ValueError) as exc:
            raise DiagnosisInputError(
                "invalid_policy", "minimum_class_score 必须是数值", "policy.minimum_class_score"
            ) from exc
        if not 0 <= values["minimum_class_score"] <= 1:
            raise DiagnosisInputError(
                "invalid_policy", "minimum_class_score 必须在 0 到 1 之间", "policy.minimum_class_score"
            )
        return cls(**values)


@dataclass
class DiagnosisSession:
    session_id: str
    project_id: str
    context: dict
    policy: DiagnosisPolicy
    created_at: str = field(default_factory=_utc_now)
    candidate_category: str | None = None
    candidate_count: int = 0
    active_event: dict | None = None
    recovery_count: int = 0
    processed_images: int = 0
    _candidate_frames: list = field(default_factory=list, repr=False)
    _responses: dict = field(default_factory=dict, repr=False)
    _lock: object = field(default_factory=threading.RLock, repr=False)

    def snapshot(self):
        return {
            "session_id": self.session_id,
            "project_id": self.project_id,
            "created_at": self.created_at,
            "context": deepcopy(self.context),
            "policy": deepcopy(self.policy.__dict__),
            "processed_images": self.processed_images,
            "candidate": {
                "category": self.candidate_category,
                "count": self.candidate_count,
                "required": self.policy.consecutive_anomaly_images,
                "counting_mode": "any_anomaly",
            },
            "active_event": deepcopy(self.active_event),
            "recovery": {
                "normal_count": self.recovery_count,
                "required": self.policy.recovery_normal_images,
            },
        }

    def process(self, frame_id, classification, observation_context=None):
        with self._lock:
            return self._process_unlocked(frame_id, classification, observation_context)

    def _process_unlocked(self, frame_id, classification, observation_context=None):
        frame_id = str(frame_id or "").strip()
        if not frame_id:
            raise DiagnosisInputError("missing_frame_id", "frame_id 不能为空", "frame_id")
        if frame_id in self._responses:
            result = deepcopy(self._responses[frame_id])
            result["idempotent_replay"] = True
            return result

        self.processed_images += 1
        category = classification["category"]
        score = classification["score"]
        effective_category = category if score >= self.policy.minimum_class_score else "LOW_SCORE"
        new_event = None
        closed_event = None

        if self.active_event:
            if effective_category == "NORMAL":
                self.recovery_count += 1
                if self.recovery_count >= self.policy.recovery_normal_images:
                    closed_event = deepcopy(self.active_event)
                    closed_event["status"] = "closed"
                    closed_event["closed_at"] = _utc_now()
                    closed_event["closed_at_frame_id"] = frame_id
                    self.active_event = None
                    self.recovery_count = 0
                    self.candidate_category = None
                    self.candidate_count = 0
            else:
                # Once an anomaly event is active, any non-normal result keeps
                # it open.  Per-frame defect-class jitter must not replace the
                # event; K consecutive normal frames are required to close it.
                self.recovery_count = 0
        elif effective_category == "NORMAL" or effective_category == "LOW_SCORE" or not classification["diagnosable"]:
            self._reset_candidate()
        else:
            self._candidate_frames.append({
                "frame_id": frame_id,
                "classification": deepcopy(classification),
                "observation_context": deepcopy(observation_context or {}),
            })
            self.candidate_count = len(self._candidate_frames)
            aggregate = self._aggregate_candidate()
            self.candidate_category = aggregate["category"]
            if self.candidate_count >= self.policy.consecutive_anomaly_images:
                new_event = self._start_event(frame_id, aggregate)

        result = {
            "session_id": self.session_id,
            "frame_id": frame_id,
            "idempotent_replay": False,
            "classification": deepcopy(classification),
            "accepted_for_counting": effective_category not in {"LOW_SCORE", "NORMAL"}
                and classification["diagnosable"],
            "new_event": deepcopy(new_event),
            "closed_event": closed_event,
            "state": self.snapshot(),
        }
        self._responses[frame_id] = deepcopy(result)
        if len(self._responses) > 1000:
            self._responses.pop(next(iter(self._responses)))
        return result

    def _aggregate_candidate(self):
        frame_count = len(self._candidate_frames)
        totals = {}
        for item in self._candidate_frames:
            for category, score in item["classification"]["class_scores"].items():
                totals[category] = totals.get(category, 0.0) + float(score)
        averages = {
            category: totals.get(category, 0.0) / frame_count
            for category in sorted(DIAGNOSABLE_CATEGORIES)
        }
        ranking = sorted(averages.items(), key=lambda item: (-item[1], item[0]))
        category, score = ranking[0]
        runner_up_score = ranking[1][1] if len(ranking) > 1 else 0.0
        margin = score - runner_up_score
        return {
            "category": category,
            "score": score,
            "aggregated_scores": averages,
            "score_margin": margin,
            "low_confidence": margin < 0.10,
            "window_frame_ids": [item["frame_id"] for item in self._candidate_frames],
            "observed_context": _average_numeric_contexts([
                item["observation_context"] for item in self._candidate_frames
            ]),
        }

    def _reset_candidate(self):
        self.candidate_category = None
        self.candidate_count = 0
        self._candidate_frames.clear()

    def _start_event(self, frame_id, aggregate):
        event = {
            "event_id": str(uuid.uuid4()),
            "category": aggregate["category"],
            "status": "active",
            "triggered_at": _utc_now(),
            "triggered_at_frame_id": frame_id,
            "trigger_score": round(aggregate["score"], 6),
            "aggregated_scores": {
                key: round(value, 6) for key, value in aggregate["aggregated_scores"].items()
            },
            "score_margin": round(aggregate["score_margin"], 6),
            "low_confidence": aggregate["low_confidence"],
            "window_frame_ids": aggregate["window_frame_ids"],
            "observed_context": aggregate["observed_context"],
        }
        self.active_event = event
        self._reset_candidate()
        self.recovery_count = 0
        return event


def _average_numeric_contexts(contexts):
    def collect(values):
        keys = set().union(*(value.keys() for value in values if isinstance(value, dict)))
        result = {}
        for key in keys:
            items = [value[key] for value in values if isinstance(value, dict) and key in value]
            numeric = [float(item) for item in items if isinstance(item, (int, float)) and not isinstance(item, bool)]
            nested = [item for item in items if isinstance(item, dict)]
            if numeric:
                result[key] = sum(numeric) / len(numeric)
            elif nested:
                result[key] = collect(nested)
        return result

    return collect(contexts)


class DiagnosisSessionRegistry:
    def __init__(self, default_policy=None):
        self.default_policy = default_policy or DiagnosisPolicy()
        self._sessions = {}
        self._lock = threading.RLock()

    def create(self, project_id, context=None, policy=None, session_id=None):
        if context is None:
            context = {}
        if not isinstance(context, dict):
            raise DiagnosisInputError("invalid_context", "context 必须是对象", "context")
        resolved_id = str(session_id or uuid.uuid4()).strip()
        if not resolved_id:
            raise DiagnosisInputError("invalid_session_id", "session_id 不能为空", "session_id")
        key = (str(project_id), resolved_id)
        with self._lock:
            if key in self._sessions:
                raise DiagnosisInputError("session_exists", "诊断会话已存在", "session_id")
            session = DiagnosisSession(
                session_id=resolved_id,
                project_id=str(project_id),
                context=deepcopy(context),
                policy=DiagnosisPolicy.from_payload(policy, self.default_policy),
            )
            self._sessions[key] = session
            return session

    def get(self, project_id, session_id):
        key = (str(project_id), str(session_id))
        with self._lock:
            session = self._sessions.get(key)
            if not session:
                raise LookupError("Diagnosis session not found")
            return session

    def close(self, project_id, session_id):
        key = (str(project_id), str(session_id))
        with self._lock:
            session = self._sessions.pop(key, None)
            if not session:
                raise LookupError("Diagnosis session not found")
            return session.snapshot()
