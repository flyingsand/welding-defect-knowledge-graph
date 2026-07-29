import uuid

import pytest

from checker_runtime import SignalRuntime, checker_catalog, project_runtime, signal_catalog
from interactive_demo import INTERACTIVE_DEMO_GRAPH


def test_catalog_contains_declared_typed_signals():
    assert any(item["key"] == "voltage_range" for item in checker_catalog())
    assert {"voltage.low", "voltage.high", "current.drop"} <= set(signal_catalog())


def test_ai_prompts_include_complete_signal_catalog_and_routing_protocol(app_module):
    extraction_prompt, _ = app_module.build_extraction_prompts("低电压异常")
    merge_prompt, _ = app_module.build_llm_node_merge_prompts({"nodes": [], "edges": []})
    for key in signal_catalog():
        assert f"key={key}" in extraction_prompt
        assert f"key={key}" in merge_prompt
    for required in ("中文描述=", "来源检查器=", "业务含义=", "典型触发=", "严重度=", "传播机制="):
        assert required in extraction_prompt
    assert "不匹配信号不激活节点" in extraction_prompt
    assert "禁止通配符" in extraction_prompt
    assert "SIGNALS_TO" in extraction_prompt
    assert "Checker -> ProcessFactor/Feature/Anomaly -> WeldingDefect" in extraction_prompt
    assert "不得生成 Checker -> Anomaly" in extraction_prompt
    assert "不得创建名称空泛" in extraction_prompt
    assert '"target": "feature_voltage_high"' in extraction_prompt


def test_legacy_project_schema_cannot_override_checker_runtime_protocol(app_module):
    prompt, user_prompt = app_module.build_extraction_prompts(
        "计算电压统计特征",
        schema_def="实体类型：DetectionMethod、Feature\n关系类型：CAN_DETECT",
    )
    assert "具体的图像处理、时序特征提取、阈值规则、分类器或检测算法必须建模为 Checker" in prompt
    assert "兼容性覆盖规则" in user_prompt
    assert "此规则优先于上方旧定义" in user_prompt


def test_ai_semantics_select_exact_voltage_direction(app_module):
    graph = app_module.load_graph_json(
        '{"nodes": ['
        '{"id":"low","label":"Feature","name":"低电压异常","properties":{}},'
        '{"id":"high","label":"Feature","name":"高电压热输入过大","properties":{}}'
        '], "edges": []}'
    )
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert nodes["low"]["properties"]["accepted_signals"] == ["voltage.low"]
    assert "voltage.high" not in nodes["low"]["properties"]["accepted_signals"]
    assert nodes["high"]["properties"]["accepted_signals"] == ["voltage.high"]
    assert "voltage.low" not in nodes["high"]["properties"]["accepted_signals"]


def test_process_factor_can_receive_and_propagate_checker_signals(app_module):
    graph = app_module.load_graph_json(
        '{"nodes": ['
        '{"id":"factor","label":"ProcessFactor","name":"焊接电压过高","properties":{}},'
        '{"id":"defect","label":"WeldingDefect","name":"烧穿","properties":{}}'
        '], "edges": ['
        '{"source":"factor","target":"defect","type":"SIGNALS_TO","properties":{}}]}'
    )
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert nodes["factor"]["properties"]["accepted_signals"] == ["voltage.high"]
    assert graph["edges"][0]["source"] == "factor"


def test_runtime_routes_checker_signal_through_process_factor():
    graph = {
        "nodes": [
            {"id": "checker", "label": "Checker", "name": "电压检查器",
             "properties": {"checker_key": "voltage_range", "input_field": "voltage.value"}},
            {"id": "factor", "label": "ProcessFactor", "name": "焊接电压过高",
             "properties": {"accepted_signals": ["voltage.high"]}},
            {"id": "defect", "label": "WeldingDefect", "name": "烧穿",
             "properties": {"accepted_signals": ["voltage.high"], "alarm_threshold": 1}},
        ],
        "edges": [
            {"source": "checker", "target": "factor", "type": "SIGNALS_TO", "properties": {}},
            {"source": "factor", "target": "defect", "type": "SIGNALS_TO", "properties": {}},
        ],
    }
    result = SignalRuntime().execute("factor-route", {"voltage": {"value": 32}}, graph)
    assert {"checker", "factor", "defect"} <= {item["id"] for item in result["active_nodes"]}
    assert {(item["source"], item["target"]) for item in result["active_edges"]} == {
        ("checker", "factor"), ("factor", "defect"),
    }


def test_unknown_ai_signal_is_diagnosed_without_dropping_batch(app_module):
    graph = app_module.load_graph_json(
        '{"nodes": ['
        '{"id":"bad","label":"Feature","name":"未知","properties":{"accepted_signals":["voltage.magic"]}},'
        '{"id":"good","label":"Feature","name":"电流跌落","properties":{}}'
        '], "edges": []}'
    )
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert nodes["bad"]["properties"]["accepted_signals"] == ["voltage.magic"]
    assert nodes["bad"]["properties"]["accepted_signals_pending_checker"] == ["voltage.magic"]
    assert "voltage.magic" in nodes["bad"]["properties"]["accepted_signals_uncertainty"]
    assert nodes["good"]["properties"]["accepted_signals"] == ["current.drop"]
    assert graph["signal_diagnostics"][0]["code"] == "missing_checker_signal"
    assert graph["signal_suggestions"][0]["checker_key"] == "voltage_magic_checker"


def test_missing_signal_filter_is_valid_and_does_not_invent_checker_signals(app_module):
    graph = app_module.load_graph_json(
        '{"nodes": ['
        '{"id":"undercut","label":"WeldingDefect","name":"咬边","properties":{}},'
        '{"id":"current_std","label":"Feature","name":"电流标准差","properties":{}},'
        '{"id":"speed","label":"ProcessFactor","name":"焊接速度","properties":{}}'
        '], "edges": [{"source":"current_std","target":"undercut","type":"SIGNALS_TO","properties":{}}]}'
    )
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert "accepted_signals" not in nodes["undercut"]["properties"]
    assert "accepted_signals" not in nodes["current_std"]["properties"]
    assert "accepted_signals" not in nodes["speed"]["properties"]
    assert "signal_diagnostics" not in graph
    assert "signal_suggestions" not in graph


def test_new_checker_outputs_are_known_during_ai_review(app_module):
    graph = app_module.normalize_graph_data(
        {
            "nodes": [
                {
                    "id": "wire_data",
                    "label": "DataType",
                    "name": "送丝速度",
                    "properties": {},
                },
                {
                    "id": "wire_checker",
                    "label": "Checker",
                    "name": "卡丝检查器",
                    "properties": {
                        "checker_key": "wire_sticking_checker",
                        "input_field": "wire.speed",
                        "input_type": "float",
                        "outputs": ["wire.sticking"],
                        "implementation_spec": "检测送丝速度异常并输出严重度",
                    },
                },
                {
                    "id": "wire_factor",
                    "label": "ProcessFactor",
                    "name": "卡丝",
                    "properties": {"accepted_signals": ["wire.sticking"]},
                },
            ],
            "edges": [
                {
                    "source": "wire_data",
                    "target": "wire_checker",
                    "type": "FEEDS_CHECKER",
                    "properties": {},
                },
                {
                    "source": "wire_checker",
                    "target": "wire_factor",
                    "type": "SIGNALS_TO",
                    "properties": {},
                },
            ],
        },
        validate_signal_filters=True,
    )
    assert graph["nodes"][2]["properties"]["accepted_signals"] == ["wire.sticking"]
    assert "signal_diagnostics" not in graph


def test_existing_unfiltered_node_remains_backward_compatible(app_module):
    graph = app_module.normalize_graph_data({
        "nodes": [{"id": "legacy", "label": "Feature", "name": "低电压异常", "properties": {}}],
        "edges": [],
    })
    assert "accepted_signals" not in graph["nodes"][0]["properties"]


def test_project_checker_context_is_in_extraction_prompt_and_reuses_real_id(app_module):
    graph = {
        "nodes": [{"id": "checker_voltage_real", "label": "Checker", "name": "电压检查器",
                   "properties": {"checker_key": "voltage_range", "input_field": "voltage.value",
                                  "low_threshold": 18, "high_threshold": 28}}],
        "edges": [],
    }
    context = app_module.build_project_checker_context(graph)
    prompt, _ = app_module.build_extraction_prompts("低电压异常", checker_context=context)
    assert "checker_voltage_real" in prompt
    assert '"outputs": ["voltage.low", "voltage.high"]' in prompt
    assert "不得在 nodes 中重新生成" in prompt
    assert "edge.source" in prompt

    parsed = app_module.load_graph_json(
        '{"nodes":[{"id":"low","label":"Anomaly","name":"低电压异常","properties":{}}],'
        '"edges":[{"source":"checker_voltage_real","target":"low","type":"SIGNALS_TO","properties":{}}]}',
        external_node_ids=context["external_node_ids"],
    )
    remapped = app_module.remap_graph_node_ids(parsed, context["external_node_ids"])
    assert remapped["edges"][0]["source"] == "checker_voltage_real"
    assert remapped["edges"][0]["target"] == remapped["nodes"][0]["id"]

    duplicate = app_module.load_graph_json(
        '{"nodes":['
        '{"id":"checker_voltage_real","label":"Checker","name":"伪造检查器","properties":{"checker_key":"fake"}},'
        '{"id":"low","label":"Anomaly","name":"低电压异常","properties":{}}],'
        '"edges":[{"source":"checker_voltage_real","target":"low","type":"SIGNALS_TO","properties":{}}]}',
        external_node_ids=context["external_node_ids"],
    )
    assert [node["id"] for node in duplicate["nodes"]] == ["low"]
    assert duplicate["signal_diagnostics"][0]["code"] == "protected_checker_redeclared"


def test_project_checker_context_keeps_graph_declared_outputs_before_restart(app_module):
    context = app_module.build_project_checker_context({
        "nodes": [{
            "id": "checker_custom_real",
            "label": "Checker",
            "name": "自定义检查器",
            "properties": {
                "checker_key": "not_loaded_until_restart",
                "input_field": "voltage.value",
                "outputs": ["voltage.custom_high"],
            },
        }],
        "edges": [],
    })
    assert context["checker_nodes"][0]["outputs"] == ["voltage.custom_high"]


def test_ai_redeclared_checker_is_reused_by_key_and_edges_are_rewritten(app_module):
    graph = app_module.load_graph_json(
        '{"nodes":['
        '{"id":"duplicate_checker","label":"Checker","name":"重复电压检查器",'
        '"properties":{"checker_key":"voltage_range"}},'
        '{"id":"high","label":"Feature","name":"电压过高",'
        '"properties":{"accepted_signals":["voltage.high"]}}'
        '],"edges":['
        '{"source":"duplicate_checker","target":"high","type":"SIGNALS_TO","properties":{}}'
        ']}',
        external_node_ids=["checker_voltage_real"],
        external_checker_ids_by_key={"voltage_range": "checker_voltage_real"},
    )
    assert [node["id"] for node in graph["nodes"]] == ["high"]
    assert graph["edges"][0]["source"] == "checker_voltage_real"
    assert graph["edges"][0]["target"] == "high"


def test_checker_signal_route_promotes_direct_anomaly_to_feature_and_fills_edge(app_module):
    context = {
        "checker_nodes": [{
            "id": "checker_voltage_real",
            "checker_key": "voltage_range",
            "outputs": ["voltage.low", "voltage.high"],
        }],
    }
    graph = {
        "nodes": [
            {
                "id": "high",
                "label": "Anomaly",
                "name": "电压过高",
                "properties": {"accepted_signals": ["voltage.high"]},
            },
            {
                "id": "low",
                "label": "Feature",
                "name": "电压过低",
                "properties": {"accepted_signals": ["voltage.low"]},
            },
        ],
        "edges": [{
            "source": "checker_voltage_real",
            "target": "high",
            "type": "SIGNALS_TO",
            "properties": {},
        }],
    }
    result = app_module.finalize_extracted_signal_routes(graph, context)
    assert result["nodes"][0]["label"] == "Feature"
    assert {
        (edge["source"], edge["target"], edge["type"])
        for edge in result["edges"]
    } == {
        ("checker_voltage_real", "high", "SIGNALS_TO"),
        ("checker_voltage_real", "low", "SIGNALS_TO"),
    }


def test_can_detect_feature_route_is_replaced_with_real_checker_signal(app_module):
    graph = {
        "nodes": [
            {
                "id": "method_voltage",
                "label": "DetectionMethod",
                "name": "电压阈值检测",
                "properties": {},
            },
            {
                "id": "high",
                "label": "Feature",
                "name": "电压过高",
                "properties": {"accepted_signals": ["voltage.high"]},
            },
        ],
        "edges": [{
            "source": "method_voltage",
            "target": "high",
            "type": "CAN_DETECT",
            "properties": {},
        }],
    }
    result = app_module.finalize_extracted_signal_routes(graph, {
        "checker_nodes": [{
            "id": "checker_voltage_real",
            "checker_key": "voltage_range",
            "outputs": ["voltage.low", "voltage.high"],
        }],
    })
    assert result["edges"] == [{
        "source": "checker_voltage_real",
        "target": "high",
        "type": "SIGNALS_TO",
        "properties": {"generated_from": "CAN_DETECT"},
    }]


def test_structured_detection_method_is_normalized_to_checker_contract(app_module):
    graph = app_module.load_graph_json(
        '{"nodes":['
        '{"id":"custom","label":"DetectionMethod","name":"灰度差特征提取",'
        '"properties":{"checker_key":"gray_difference_checker","input_field":"image.pixels",'
        '"input_type":"json","outputs":["image.gray_difference"],'
        '"implementation_spec":"计算图像左右灰度差并输出严重度"}},'
        '{"id":"feature","label":"Feature","name":"左右灰度差",'
        '"properties":{"accepted_signals":["image.gray_difference"]}}'
        '],"edges":['
        '{"source":"custom","target":"data_image_real","type":"USES_MODALITY","properties":{}},'
        '{"source":"custom","target":"feature","type":"CAN_DETECT","properties":{}}'
        ']}',
        external_node_ids=["data_image_real"],
        external_data_type_ids=["data_image_real"],
    )
    checker = next(node for node in graph["nodes"] if node["id"] == "custom")
    assert checker["label"] == "Checker"
    assert {
        (edge["source"], edge["target"], edge["type"])
        for edge in graph["edges"]
    } == {
        ("data_image_real", "custom", "FEEDS_CHECKER"),
        ("custom", "feature", "SIGNALS_TO"),
    }


def test_unbacked_detection_method_feature_route_requires_checker_candidate(app_module):
    with pytest.raises(app_module.GraphValidationError) as exc:
        app_module.load_graph_json(
            '{"nodes":['
            '{"id":"method","label":"DetectionMethod","name":"统计特征提取","properties":{}},'
            '{"id":"feature","label":"Feature","name":"标准差","properties":{}}'
            '],"edges":['
            '{"source":"method","target":"feature","type":"CAN_DETECT","properties":{}}'
            ']}'
        )
    assert exc.value.code == "executable_method_requires_checker"


def test_existing_data_types_are_passed_to_ai_and_reused_as_edge_endpoints(app_module):
    graph = {
        "nodes": [
            {"id": "data_current_real", "label": "DataType", "name": "电流数据",
             "properties": {"modality": "current"}},
            {"id": "feature_drop", "label": "Feature", "name": "电流跌落", "properties": {}},
        ],
        "edges": [],
    }
    context = app_module.build_project_checker_context(graph)
    prompt, _ = app_module.build_extraction_prompts("电流数据具有跌落特征", checker_context=context)
    assert '"id": "data_current_real"' in prompt
    assert '"modality": "current"' in prompt
    assert "必须直接使用其真实 id" in prompt
    assert "禁止使用 ImageData、VoltageSignal、CurrentSignal、SoundSignal" in prompt
    assert "禁止用 HAS_FEATURE 或 CAN_DETECT 替代信号链路" in prompt
    assert "DataType -[FEEDS_CHECKER]-> Checker" in prompt
    assert "data_current_real" in context["external_node_ids"]

    parsed = app_module.load_graph_json(
        '{"nodes":[{"id":"drop","label":"Feature","name":"电流跌落","properties":{}}],'
        '"edges":[{"source":"data_current_real","target":"drop","type":"SIGNALS_TO","properties":{}}]}',
        external_node_ids=context["external_node_ids"],
    )
    assert parsed["edges"][0]["source"] == "data_current_real"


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
