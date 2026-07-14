import pytest
import uuid


def test_create_node_validates_and_inserts(app_module, monkeypatch):
    calls = []
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda pid: None)
    monkeypatch.setattr(app_module, "graph_counts", lambda pid: {"node_count": 1, "edge_count": 0})

    def fake_run(query, params=None):
        calls.append((query, params))
        return [{"count": 0}] if "count(n)" in query else []

    monkeypatch.setattr(app_module, "run_cypher", fake_run)
    result = app_module.create_graph_node("p", {
        "id": "node-1", "name": "气孔", "label": "Welding Defect",
        "properties": {"score": 0.9},
    })

    assert result["node"]["id"].startswith("node_")
    assert result["node"]["id"] != "node-1"
    uuid.UUID(result["node"]["id"].removeprefix("node_"))
    assert result["node"]["name"] == "气孔"
    assert result["node"]["label"] == "Welding_Defect"
    assert result["node"]["properties"] == {"score": 0.9}
    assert "CREATE (n:`Welding_Defect`)" in calls[0][0]
    assert calls[0][1]["properties"]["project_id"] == "p"
    second = app_module.create_graph_node("p", {"name": "裂纹", "label": "WeldingDefect"})
    assert second["node"]["id"] != result["node"]["id"]


def test_remap_graph_node_ids_rewrites_edges(app_module):
    graph = {
        "nodes": [
            {"id": "old-a", "name": "A", "label": "Entity", "properties": {}},
            {"id": "old-b", "name": "B", "label": "Entity", "properties": {}},
        ],
        "edges": [{"source": "old-a", "target": "old-b", "type": "REL", "properties": {}}],
    }
    remapped = app_module.remap_graph_node_ids(graph)
    ids = {node["id"] for node in remapped["nodes"]}
    assert len(ids) == 2
    assert all(node_id.startswith("node_") for node_id in ids)
    assert remapped["edges"][0]["source"] in ids
    assert remapped["edges"][0]["target"] in ids


def test_create_node_ignores_client_id_and_rejects_system_properties(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda pid: None)
    monkeypatch.setattr(app_module, "graph_counts", lambda pid: {"node_count": 1, "edge_count": 0})
    monkeypatch.setattr(app_module, "run_cypher", lambda *args: [])
    result = app_module.create_graph_node("p", {"id": "client-chosen", "name": "N", "label": "Entity"})
    assert result["node"]["id"] != "client-chosen"
    with pytest.raises(app_module.GraphValidationError, match="系统属性"):
        app_module.create_graph_node("p", {
            "id": "n2", "name": "N", "label": "Entity", "properties": {"project_id": "other"}
        })


def test_update_node_keeps_id_and_replaces_label(app_module, monkeypatch):
    calls = []
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda pid: None)
    monkeypatch.setattr(app_module, "graph_counts", lambda pid: {"node_count": 1, "edge_count": 0})

    def fake_run(query, params=None):
        calls.append(query)
        return [{"labels": ["OldLabel"]}] if "RETURN labels" in query else []

    monkeypatch.setattr(app_module, "run_cypher", fake_run)
    result = app_module.update_graph_node("p", "n", {
        "id": "n", "name": "New", "label": "NewLabel", "properties": {"active": True}
    })
    assert result["node"]["label"] == "NewLabel"
    assert "SET n:`NewLabel`" in calls[1]
    assert "REMOVE n:`OldLabel`" in calls[1]
    with pytest.raises(app_module.GraphValidationError, match="ID"):
        app_module.update_graph_node("p", "n", {"id": "changed", "name": "N", "label": "Entity"})


def test_delete_node_reports_cascaded_relationships(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda pid: None)
    monkeypatch.setattr(app_module, "graph_counts", lambda pid: {"node_count": 0, "edge_count": 0})
    queries = []

    def fake_run(query, params=None):
        queries.append(query)
        return [{"exists": True, "relationship_count": 3}] if "relationship_count" in query else []

    monkeypatch.setattr(app_module, "run_cypher", fake_run)
    result = app_module.delete_graph_node("p", "n")
    assert result["deleted_relationship_count"] == 3
    assert any("DETACH DELETE" in query for query in queries)


def test_relationship_create_update_delete(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda pid: None)
    monkeypatch.setattr(app_module, "ensure_relationship_nodes", lambda *args: None)
    monkeypatch.setattr(app_module, "graph_counts", lambda pid: {"node_count": 2, "edge_count": 1})
    exists = iter([False, True, False, True])
    monkeypatch.setattr(app_module, "relationship_exists", lambda *args: next(exists))
    queries = []
    monkeypatch.setattr(app_module, "run_cypher", lambda query, params=None: queries.append(query) or [])

    created = app_module.create_graph_relationship("p", {
        "source": "a", "target": "b", "type": "related to", "properties": {"weight": 2}
    })
    assert created["relationship"]["type"] == "related_to"
    updated = app_module.update_graph_relationship("p", {
        "original": {"source": "a", "target": "b", "type": "related_to"},
        "relationship": {"source": "b", "target": "a", "type": "CAUSES", "properties": {}},
    })
    assert updated["relationship"]["source"] == "b"
    deleted = app_module.delete_graph_relationship("p", {"source": "b", "target": "a", "type": "CAUSES"})
    assert deleted["deleted_relationship"]["type"] == "CAUSES"
    assert any("DELETE old CREATE" in query for query in queries)
    assert any("DELETE r" in query for query in queries)


def test_relationship_rejects_missing_nodes_and_duplicates(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda pid: None)
    monkeypatch.setattr(app_module, "run_cypher", lambda *args: [{"ids": ["a"]}])
    with pytest.raises(app_module.GraphValidationError, match="b"):
        app_module.create_graph_relationship("p", {"source": "a", "target": "b", "type": "REL"})

    monkeypatch.setattr(app_module, "ensure_relationship_nodes", lambda *args: None)
    monkeypatch.setattr(app_module, "relationship_exists", lambda *args: True)
    with pytest.raises(FileExistsError, match="关系已存在"):
        app_module.create_graph_relationship("p", {"source": "a", "target": "b", "type": "REL"})
