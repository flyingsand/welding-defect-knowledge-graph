"""Typed checker registry and in-memory signal propagation runtime."""

from collections import defaultdict, deque
from dataclasses import dataclass
from functools import wraps
import json
import threading


@dataclass(frozen=True)
class CheckerDefinition:
    key: str
    outputs: tuple[str, ...]
    description: str
    function: object
    signal_metadata: dict


CHECKERS: dict[str, CheckerDefinition] = {}


def checker(key, *, outputs, description="", signal_metadata=None):
    """Register a trusted function as a graph checker."""
    key = str(key or "").strip()
    output_keys = tuple(dict.fromkeys(str(item).strip() for item in outputs if str(item).strip()))
    if not key or not output_keys:
        raise ValueError("checker key and outputs must not be empty")

    def decorate(function):
        if key in CHECKERS:
            raise ValueError(f"checker already registered: {key}")
        metadata = dict(signal_metadata or {})
        missing_metadata = [output for output in output_keys if output not in metadata]
        if missing_metadata:
            raise ValueError(f"signal metadata missing: {', '.join(missing_metadata)}")
        definition = CheckerDefinition(key, output_keys, str(description), function, metadata)
        CHECKERS[key] = definition

        @wraps(function)
        def wrapped(*args, **kwargs):
            return function(*args, **kwargs)

        wrapped.checker_definition = definition
        return wrapped

    return decorate


def checker_catalog():
    return [
        {"key": item.key, "outputs": list(item.outputs), "description": item.description}
        for item in sorted(CHECKERS.values(), key=lambda item: item.key)
    ]


def signal_catalog():
    return sorted({output for item in CHECKERS.values() for output in item.outputs})


def signal_catalog_details():
    """Return the authoritative, prompt-safe catalog for every trusted output."""
    details = []
    for definition in sorted(CHECKERS.values(), key=lambda item: item.key):
        for output in definition.outputs:
            metadata = definition.signal_metadata[output]
            details.append({
                "key": output,
                "description_zh": metadata["description_zh"],
                "checker_key": definition.key,
                "checker_description": definition.description,
                "business_meaning": metadata["business_meaning"],
                "typical_trigger": metadata["typical_trigger"],
                "severity_meaning": metadata["severity_meaning"],
                "propagation": (
                    "仅沿 SIGNALS_TO 有向关系传播；到达节点时先应用 accepted_signals "
                    "精确过滤，被拒绝则该节点不激活且不再向下游传播；severity 和原始 key 保持不变。"
                ),
            })
    return details


def nested_value(data, path):
    current = data
    for part in str(path or "").split("."):
        if not part or not isinstance(current, dict) or part not in current:
            raise KeyError(path)
        current = current[part]
    return current


def normalize_signals(definition, raw_signals):
    if raw_signals is None:
        raw_signals = []
    if not isinstance(raw_signals, list):
        raise ValueError("checker must return a signal list")
    normalized = {}
    diagnostics = []
    for raw in raw_signals:
        if not isinstance(raw, dict):
            diagnostics.append({"code": "invalid_signal", "message": "signal must be an object"})
            continue
        key = str(raw.get("key") or "").strip()
        if key not in definition.outputs:
            diagnostics.append({"code": "undeclared_signal", "signal_key": key,
                                "message": f"checker did not declare signal: {key}"})
            continue
        try:
            severity = float(raw.get("severity", 1))
            if severity < 0 or severity > 1:
                raise ValueError
            value = raw.get("value")
            details = raw.get("details", {})
            json.dumps({"value": value, "details": details})
            if not isinstance(details, dict):
                raise TypeError
        except (TypeError, ValueError):
            diagnostics.append({"code": "invalid_signal_value", "signal_key": key,
                                "message": f"invalid signal payload: {key}"})
            continue
        signal = {"key": key, "value": value, "severity": severity,
                  "message": str(raw.get("message") or ""), "details": details}
        previous = normalized.get(key)
        if previous:
            diagnostics.append({"code": "duplicate_signal", "signal_key": key,
                                "message": f"duplicate signal collapsed: {key}"})
        if not previous or signal["severity"] > previous["severity"]:
            normalized[key] = signal
    return list(normalized.values()), diagnostics


class SignalRuntime:
    """Keep one cumulative demo window and route typed signals through a graph."""

    def __init__(self, max_depth=32):
        self.max_depth = max_depth
        self._lock = threading.RLock()
        self.reset()

    def reset(self, run_id=None):
        with getattr(self, "_lock", threading.RLock()):
            self.run_id = run_id
            self.defect_hits = defaultdict(dict)
            self.alerted_defects = set()
            self.last_result = self._empty_result(run_id)
            return self.last_result

    @staticmethod
    def _empty_result(run_id):
        return {"run_id": run_id, "checker_results": [], "signals": [],
                "active_nodes": [], "active_edges": [], "filtered": [],
                "node_signals": [], "defects": [], "alerts": [], "new_alerts": [],
                "diagnostics": []}

    def current(self):
        with self._lock:
            return json.loads(json.dumps(self.last_result, ensure_ascii=False))

    def execute(self, run_id, input_data, graph):
        if not isinstance(input_data, dict):
            raise ValueError("input must be an object")
        with self._lock:
            if run_id != self.run_id:
                self.reset(run_id)
            result = self._empty_result(run_id)
            nodes = {node["id"]: node for node in graph.get("nodes", [])}
            outgoing = defaultdict(list)
            for edge in graph.get("edges", []):
                if edge.get("type") == "SIGNALS_TO":
                    outgoing[edge["source"]].append(edge)

            active_nodes = {}
            active_edges = {}
            node_signals = {}
            for node in nodes.values():
                properties = node.get("properties") or {}
                checker_key = str(properties.get("checker_key") or "").strip()
                if not checker_key:
                    continue
                definition = CHECKERS.get(checker_key)
                checker_result = {"checker_id": node["id"], "checker_key": checker_key,
                                  "input_field": properties.get("input_field"), "signals": []}
                if not definition:
                    result["diagnostics"].append({"code": "unknown_checker", "node_id": node["id"],
                                                  "message": f"未注册检查器：{checker_key}"})
                    result["checker_results"].append(checker_result)
                    continue
                try:
                    value = nested_value(input_data, properties.get("input_field"))
                    checker_result["input"] = value
                    raw_signals = definition.function(value, dict(properties))
                    signals, diagnostics = normalize_signals(definition, raw_signals)
                    result["diagnostics"].extend({**item, "node_id": node["id"]} for item in diagnostics)
                except KeyError:
                    result["diagnostics"].append({"code": "missing_input", "node_id": node["id"],
                                                  "field": properties.get("input_field"),
                                                  "message": f"缺少输入字段：{properties.get('input_field')}"})
                    signals = []
                except Exception as exc:
                    result["diagnostics"].append({"code": "checker_error", "node_id": node["id"],
                                                  "message": f"{checker_key}: {exc}"})
                    signals = []
                for signal in signals:
                    envelope = {**signal, "checker_id": node["id"], "checker_key": checker_key,
                                "path": [node["id"]]}
                    result["signals"].append(envelope)
                    checker_result["signals"].append(signal)
                    active_nodes[node["id"]] = max(active_nodes.get(node["id"], 0), signal["severity"])
                    self._propagate(envelope, nodes, outgoing, result, active_nodes, active_edges, node_signals)
                result["checker_results"].append(checker_result)

            result["active_nodes"] = [
                {"id": node_id, "severity": severity} for node_id, severity in active_nodes.items()
            ]
            result["active_edges"] = list(active_edges.values())
            result["node_signals"] = list(node_signals.values())
            result["defects"] = self._defect_summaries(nodes)
            new_alerts = []
            for defect in result["defects"]:
                if defect["alarmed"] and defect["id"] not in self.alerted_defects:
                    self.alerted_defects.add(defect["id"])
                    new_alerts.append(defect)
            result["new_alerts"] = new_alerts
            result["alerts"] = [item for item in result["defects"] if item["id"] in self.alerted_defects]
            self.last_result = result
            return self.current()

    def _propagate(self, envelope, nodes, outgoing, result, active_nodes, active_edges, node_signals):
        queue = deque([(envelope["checker_id"], envelope["path"], 0)])
        visited = set()
        while queue:
            current, path, depth = queue.popleft()
            state_key = (current, envelope["checker_id"], envelope["key"])
            if state_key in visited:
                continue
            visited.add(state_key)
            if depth >= self.max_depth:
                result["diagnostics"].append({"code": "max_depth", "node_id": current,
                                              "signal_key": envelope["key"],
                                              "message": "signal propagation reached maximum depth"})
                continue
            for edge in outgoing.get(current, []):
                target_id = edge["target"]
                target = nodes.get(target_id)
                if not target:
                    continue
                properties = target.get("properties") or {}
                accepted = properties.get("accepted_signals", None)
                valid_filter = accepted is None or (
                    isinstance(accepted, list) and all(isinstance(item, str) for item in accepted)
                )
                if not valid_filter:
                    result["filtered"].append({"node_id": target_id, "signal_key": envelope["key"],
                                               "reason": "invalid accepted_signals configuration"})
                    continue
                if accepted is not None and envelope["key"] not in accepted:
                    result["filtered"].append({"node_id": target_id, "signal_key": envelope["key"],
                                               "reason": "signal key is not accepted"})
                    continue
                edge_key = (edge["source"], target_id, envelope["checker_id"], envelope["key"])
                active_edges[edge_key] = {"source": edge["source"], "target": target_id,
                                          "checker_id": envelope["checker_id"],
                                          "signal_key": envelope["key"], "severity": envelope["severity"]}
                active_nodes[target_id] = max(active_nodes.get(target_id, 0), envelope["severity"])
                next_path = path + [target_id]
                node_signal_key = (target_id, envelope["checker_id"], envelope["key"])
                node_signals[node_signal_key] = {
                    "node_id": target_id, "checker_id": envelope["checker_id"],
                    "signal_key": envelope["key"], "severity": envelope["severity"],
                    "forwarded": bool(outgoing.get(target_id)), "path": next_path,
                }
                if target.get("label") == "WeldingDefect":
                    identity = f'{envelope["checker_id"]}:{envelope["key"]}'
                    hit = {"checker_id": envelope["checker_id"], "checker_key": envelope["checker_key"],
                           "signal_key": envelope["key"], "value": envelope["value"],
                           "severity": envelope["severity"], "message": envelope["message"],
                           "path": next_path}
                    previous = self.defect_hits[target_id].get(identity)
                    if not previous or hit["severity"] > previous["severity"]:
                        self.defect_hits[target_id][identity] = hit
                queue.append((target_id, next_path, depth + 1))

    def _defect_summaries(self, nodes):
        summaries = []
        for defect_id, hits in self.defect_hits.items():
            node = nodes.get(defect_id)
            if not node:
                continue
            try:
                threshold = max(1, int((node.get("properties") or {}).get("alarm_threshold", 2)))
            except (TypeError, ValueError):
                threshold = 2
            summaries.append({"id": defect_id, "name": node.get("name", defect_id),
                              "count": len(hits), "threshold": threshold,
                              "alarmed": len(hits) >= threshold, "hits": list(hits.values())})
        return summaries


runtime = SignalRuntime()

_project_runtimes = {}
_project_runtimes_lock = threading.RLock()


def project_runtime(project_id):
    """Return an isolated in-memory runtime for one editable project."""
    with _project_runtimes_lock:
        if project_id not in _project_runtimes:
            _project_runtimes[project_id] = SignalRuntime()
        return _project_runtimes[project_id]
