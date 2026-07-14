import json

import pytest


def test_load_graph_json_accepts_valid_graph(app_module, sample_graph_json):
    result = app_module.load_graph_json(sample_graph_json)

    assert len(result["nodes"]) == 2
    assert len(result["edges"]) == 1


def test_load_graph_json_rejects_non_json(app_module):
    with pytest.raises(ValueError, match="不是合法 JSON"):
        app_module.load_graph_json("这不是 JSON")


def test_load_graph_json_rejects_missing_nodes_or_edges(app_module):
    with pytest.raises(ValueError, match="缺少 nodes 或 edges"):
        app_module.load_graph_json(json.dumps({"nodes": []}, ensure_ascii=False))


def test_normalize_graph_data_rejects_node_without_id_or_label(app_module, sample_graph):
    sample_graph["nodes"][0].pop("id")

    with pytest.raises(ValueError, match="缺少 id 或 label"):
        app_module.normalize_graph_data(sample_graph)


def test_normalize_graph_data_rejects_edge_target_not_in_nodes(app_module, sample_graph):
    sample_graph["edges"][0]["target"] = "missing_node"

    with pytest.raises(ValueError, match="引用了不存在的节点"):
        app_module.normalize_graph_data(sample_graph)


def test_normalize_graph_data_rejects_non_object_properties(app_module, sample_graph):
    sample_graph["nodes"][0]["properties"] = "not an object"

    with pytest.raises(ValueError, match="properties 必须是 JSON 对象"):
        app_module.normalize_graph_data(sample_graph)
