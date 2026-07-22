import uuid

from checker_runtime import SignalRuntime, checker_catalog, project_runtime, signal_catalog
from interactive_demo import INTERACTIVE_DEMO_GRAPH


def test_catalog_contains_declared_typed_signals():
    assert any(item["key"] == "voltage_range" for item in checker_catalog())
    assert {"voltage.low", "voltage.high", "current.drop"} <= set(signal_catalog())


def test_demo_models_data_types_without_propagating_over_feed_edges():
    data_nodes = [node for node in INTERACTIVE_DEMO_GRAPH["nodes"] if node["label"] == "DataType"]
    feed_edges = [edge for edge in INTERACTIVE_DEMO_GRAPH["edges"] if edge["type"] == "FEEDS_CHECKER"]
    assert {node["properties"]["modality"] for node in data_nodes} == {"voltage", "current", "sound", "image"}
    assert len(feed_edges) == 4
    result = SignalRuntime().execute("data-run", {
        "voltage": {"value": 16}, "current": {"drop": 8},
        "sound": {"energy": .2}, "image": {"porosity_confidence": .1},
    }, INTERACTIVE_DEMO_GRAPH)
    assert not ({node["id"] for node in data_nodes} & {item["id"] for item in result["active_nodes"]})


def test_low_voltage_is_filtered_from_high_branch_and_propagates_to_defect():
    runtime = SignalRuntime()
    result = runtime.execute("run-1", {
        "voltage": {"value": 16}, "current": {"drop": 10},
        "sound": {"energy": .2}, "image": {"porosity_confidence": .1},
    }, INTERACTIVE_DEMO_GRAPH)
    active_ids = {item["id"] for item in result["active_nodes"]}
    assert "anomaly_voltage_low" in active_ids
    assert "anomaly_voltage_high" not in active_ids
    assert "defect_porosity_live" in active_ids
    assert any(item["node_id"] == "anomaly_voltage_high" and item["signal_key"] == "voltage.low"
               for item in result["filtered"])


def test_alerts_are_cumulative_and_fire_once_per_window():
    runtime = SignalRuntime()
    data = {"voltage": {"value": 16}, "current": {"drop": 48},
            "sound": {"energy": .2}, "image": {"porosity_confidence": .1}}
    first = runtime.execute("run-1", data, INTERACTIVE_DEMO_GRAPH)
    assert [item["id"] for item in first["new_alerts"]] == ["defect_porosity_live"]
    second = runtime.execute("run-1", data, INTERACTIVE_DEMO_GRAPH)
    assert second["new_alerts"] == []
    third = runtime.execute("run-2", data, INTERACTIVE_DEMO_GRAPH)
    assert [item["id"] for item in third["new_alerts"]] == ["defect_porosity_live"]


def test_empty_filter_blocks_every_signal():
    graph = {"nodes": [
        {"id": "checker", "label": "Checker", "name": "V", "properties":
         {"checker_key": "voltage_range", "input_field": "value"}},
        {"id": "blocked", "label": "Feature", "name": "B", "properties": {"accepted_signals": []}},
    ], "edges": [{"source": "checker", "target": "blocked", "type": "SIGNALS_TO", "properties": {}}]}
    result = SignalRuntime().execute(str(uuid.uuid4()), {"value": 40}, graph)
    assert {item["id"] for item in result["active_nodes"]} == {"checker"}
    assert result["filtered"][0]["node_id"] == "blocked"


def test_project_runtimes_are_isolated():
    first = project_runtime("project-a")
    second = project_runtime("project-b")
    assert first is project_runtime("project-a")
    assert first is not second
    first.reset("window-a")
    second.reset("window-b")
    assert first.current()["run_id"] == "window-a"
    assert second.current()["run_id"] == "window-b"


def test_checker_merge_protection_and_representative(app_module):
    checker_node = {"id": "checker-v", "label": "DetectionMethod", "name": "电压检测", "properties":
                    {"checker_key": "voltage_range", "input_field": "voltage.value",
                     "accepted_signals": ["voltage.low"]}}
    ordinary = {"id": "method-v", "label": "DetectionMethod", "name": "电压检测", "properties":
                {"checker_key": "", "accepted_signals": ["voltage.high"], "description": "ordinary"}}
    merged = app_module.merge_graph_data([{"nodes": [ordinary, checker_node], "edges": []}])
    assert len(merged["nodes"]) == 1
    node = merged["nodes"][0]
    assert node["id"] == "checker-v"
    assert node["properties"]["checker_key"] == "voltage_range"
    assert node["properties"]["accepted_signals"] == ["voltage.high", "voltage.low"]

    graph = {"nodes": [checker_node, {**checker_node, "id": "checker-v-2"}], "edges": []}
    groups, skipped = app_module.load_llm_merge_groups(
        '{"groups":[{"node_ids":["checker-v","checker-v-2"],"reason":"same"}]}', graph
    )
    assert groups == []
    assert skipped[0]["reason"] == "检查器节点之间禁止合并"
