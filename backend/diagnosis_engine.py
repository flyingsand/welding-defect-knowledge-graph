"""Explainable retrieval over the reviewed v2 diagnostic graph."""

from __future__ import annotations

from copy import deepcopy


LEGACY_DEFECT_NAMES = {
    "POROSITY": {"气孔"},
    "BURN_THROUGH": {"烧穿", "焊漏"},
    "WELD_MISALIGNMENT": {"焊偏", "偏焊"},
    "LACK_OF_FUSION": {"未熔合", "未融合"},
    "INCOMPLETE_PENETRATION": {"未焊透"},
}


def _reviewed(item):
    properties = item.get("properties") or {}
    return properties.get("review_status", properties.get("status", "draft")) == "reviewed"


def diagnose_from_graph(graph, defect_code, context, limit=3):
    nodes = {node.get("id"): node for node in graph.get("nodes", [])}
    defects = [
        node for node in nodes.values()
        if node.get("label") == "DefectType"
        and (node.get("properties") or {}).get("code") == defect_code
        and _reviewed(node)
    ]
    if not defects:
        return _diagnose_legacy_graph(graph, nodes, defect_code, context, limit)

    defect = defects[0]
    incoming = {}
    for edge in graph.get("edges", []):
        if edge.get("type") != "CONTRIBUTES_TO" or not _reviewed(edge):
            continue
        incoming.setdefault(edge.get("target"), []).append(edge)

    paths = []

    def walk(target_id, edges, seen):
        if len(edges) >= 4:
            paths.append(list(reversed(edges)))
            return
        parents = incoming.get(target_id, [])
        if not parents:
            if edges:
                paths.append(list(reversed(edges)))
            return
        for edge in parents:
            source = edge.get("source")
            if source in seen or source not in nodes:
                continue
            walk(source, edges + [edge], seen | {source})

    walk(defect["id"], [], {defect["id"]})
    candidates = [_score_path(path, nodes, context) for path in paths]
    candidates.sort(key=lambda item: (-item["match_score"], item["path_id"]))
    cases = _similar_cases(graph, nodes, defect["id"], limit)
    return {
        "status": "matched" if candidates else "knowledge_unavailable",
        "defect_code": defect_code,
        "defect_name": defect.get("name"),
        "cause_candidates": candidates[:limit],
        "similar_cases": cases,
        "knowledge_schema": "reviewed_v2",
        "review_warning": None,
        "message": None if candidates else "该缺陷尚无可用的已审核因果路径",
    }


def _diagnose_legacy_graph(graph, nodes, defect_code, context, limit):
    """Read the current project graph without presenting it as reviewed v2 knowledge."""
    accepted_names = LEGACY_DEFECT_NAMES.get(defect_code, set())
    defects = [
        node for node in nodes.values()
        if node.get("label") == "WeldingDefect" and node.get("name") in accepted_names
    ]
    if not defects:
        return {
            "status": "knowledge_unavailable",
            "defect_code": defect_code,
            "cause_candidates": [],
            "similar_cases": [],
            "knowledge_schema": "none",
            "review_warning": None,
            "message": "图谱中暂无该缺陷的诊断知识",
        }

    defect = defects[0]
    incoming = {}
    for edge in graph.get("edges", []):
        if edge.get("type") == "MAY_CAUSE":
            incoming.setdefault(edge.get("target"), []).append(edge)

    paths = []

    def walk(target_id, edges, seen):
        if len(edges) >= 4:
            paths.append(list(reversed(edges)))
            return
        parents = incoming.get(target_id, [])
        if not parents:
            if edges:
                paths.append(list(reversed(edges)))
            return
        for edge in parents:
            source = edge.get("source")
            if source in seen or source not in nodes:
                continue
            walk(source, edges + [edge], seen | {source})

    walk(defect["id"], [], {defect["id"]})
    candidates = [_score_path(path, nodes, context) for path in paths]
    candidates.sort(key=lambda item: (-item["match_score"], item["path_id"]))
    cases = _legacy_cases(graph, nodes, defect["id"], limit)
    return {
        "status": "matched" if candidates else "knowledge_unavailable",
        "defect_code": defect_code,
        "defect_name": defect.get("name"),
        "cause_candidates": candidates[:limit],
        "similar_cases": cases,
        "knowledge_schema": "legacy_compatibility",
        "review_warning": "当前候选来自旧版图谱，尚未迁移为已审核的因果路径，仅供人工复核。",
        "message": None if candidates else "该缺陷节点尚未连接原因候选",
    }


def _score_path(path, nodes, context):
    edge_weights = []
    node_path = []
    matched = []
    contradicted = []
    missing = []
    for edge in path:
        properties = edge.get("properties") or {}
        try:
            edge_weights.append(float(properties.get("weight", 0.5)))
        except (TypeError, ValueError):
            edge_weights.append(0.5)
        source_node = nodes[edge["source"]]
        node_path.append({
            "id": source_node["id"], "type": source_node.get("label"),
            "name": source_node.get("name"),
        })
        if source_node.get("label") == "AbnormalCondition":
            result = _evaluate_condition(source_node.get("properties") or {}, context)
            (matched if result == "matched" else contradicted if result == "contradicted" else missing).append(
                source_node.get("name")
            )
    target = nodes[path[-1]["target"]]
    node_path.append({"id": target["id"], "type": target.get("label"), "name": target.get("name")})
    base = (sum(edge_weights) / len(edge_weights)) * 70 if edge_weights else 0
    score = max(0.0, min(100.0, base + len(matched) * 15 - len(contradicted) * 15 - len(missing) * 5))
    first = node_path[0]
    return {
        "path_id": "->".join(node["id"] for node in node_path),
        "title": first["name"],
        "match_score": round(score, 2),
        "low_match": score < 50,
        "path": node_path,
        "matched_conditions": matched,
        "contradicted_conditions": contradicted,
        "missing_conditions": missing,
    }


def _evaluate_condition(properties, context):
    field = str(properties.get("field") or "").strip()
    if not field:
        return "missing"
    value = context
    for part in field.split("."):
        if not isinstance(value, dict) or part not in value:
            return "missing"
        value = value[part]
    expected = properties.get("value")
    operator = properties.get("operator", "eq")
    try:
        if operator == "gt":
            return "matched" if float(value) > float(expected) else "contradicted"
        if operator == "gte":
            return "matched" if float(value) >= float(expected) else "contradicted"
        if operator == "lt":
            return "matched" if float(value) < float(expected) else "contradicted"
        if operator == "lte":
            return "matched" if float(value) <= float(expected) else "contradicted"
        if operator == "in":
            return "matched" if value in (expected or []) else "contradicted"
        return "matched" if value == expected else "contradicted"
    except (TypeError, ValueError):
        return "missing"


def _similar_cases(graph, nodes, defect_id, limit):
    cases = []
    for edge in graph.get("edges", []):
        if edge.get("type") not in {"CONFIRMED", "INSTANCE_OF"} or edge.get("target") != defect_id:
            continue
        case = nodes.get(edge.get("source"))
        if not case or case.get("label") != "HistoricalCase" or not _reviewed(case):
            continue
        cases.append({
            "id": case["id"], "name": case.get("name"),
            "properties": deepcopy(case.get("properties") or {}),
        })
    return cases[:limit]


def _legacy_cases(graph, nodes, defect_id, limit):
    cases = []
    for edge in graph.get("edges", []):
        if edge.get("type") != "BELONGS_TO" or edge.get("target") != defect_id:
            continue
        case = nodes.get(edge.get("source"))
        if not case or case.get("label") != "Sample":
            continue
        cases.append({
            "id": case["id"], "name": case.get("name"),
            "properties": deepcopy(case.get("properties") or {}),
        })
    return cases[:limit]
