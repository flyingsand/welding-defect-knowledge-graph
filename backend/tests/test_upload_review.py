import io


def prepare_review_db(app_module, monkeypatch, tmp_path):
    db_path = tmp_path / "review.db"
    monkeypatch.setattr(app_module, "DB_PATH", str(db_path))
    app_module.init_db()
    db = app_module.get_db()
    db.execute(
        "INSERT INTO projects (id, name, created_at, updated_at) VALUES (?,?,?,?)",
        ("project-1", "审核测试", "now", "now"),
    )
    db.commit()
    db.close()


def test_upload_returns_review_candidates_without_inserting(
    app_module, sample_graph, monkeypatch, tmp_path
):
    prepare_review_db(app_module, monkeypatch, tmp_path)
    monkeypatch.setattr(app_module, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(app_module, "parse_file", lambda path: "气孔可通过视觉检测识别")
    monkeypatch.setattr(app_module, "get_graph_data", lambda project_id: {"nodes": [], "edges": []})
    monkeypatch.setattr(app_module, "extract_entities_with_llm", lambda *args, **kwargs: sample_graph)
    inserted = []
    monkeypatch.setattr(app_module, "insert_graph_data", lambda *args: inserted.append(args))

    client = app_module.app.test_client()
    response = client.post(
        "/api/projects/project-1/upload",
        data={"file": (io.BytesIO(b"content"), "source.txt")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    assert response.json["status"] == "awaiting_review"
    assert response.json["graph_data"] == sample_graph
    assert inserted == []


def test_confirm_upload_inserts_only_reviewed_graph(
    app_module, sample_graph, monkeypatch, tmp_path
):
    prepare_review_db(app_module, monkeypatch, tmp_path)
    db = app_module.get_db()
    db.execute(
        "INSERT INTO upload_history (id, project_id, filename, status, created_at) VALUES (?,?,?,?,?)",
        ("upload-1", "project-1", "source.txt", "awaiting_review", "now"),
    )
    db.commit()
    db.close()
    approved = {"nodes": [sample_graph["nodes"][0]], "edges": []}
    inserted = []
    monkeypatch.setattr(app_module, "get_graph_data", lambda project_id: {"nodes": [], "edges": []})

    def fake_insert(project_id, graph_data):
        inserted.append((project_id, graph_data))
        return len(graph_data["nodes"]), len(graph_data["edges"])

    monkeypatch.setattr(app_module, "insert_graph_data", fake_insert)
    client = app_module.app.test_client()
    response = client.post(
        "/api/projects/project-1/uploads/upload-1/confirm",
        json={"graph_data": approved},
    )

    assert response.status_code == 200
    assert response.json["node_count"] == 1
    assert response.json["edge_count"] == 0
    assert inserted == [("project-1", approved)]
    db = app_module.get_db()
    row = db.execute("SELECT status, node_count, edge_count FROM upload_history WHERE id='upload-1'").fetchone()
    db.close()
    assert dict(row) == {"status": "done", "node_count": 1, "edge_count": 0}


def test_confirm_upload_rejects_relationship_to_removed_node(
    app_module, sample_graph, monkeypatch, tmp_path
):
    prepare_review_db(app_module, monkeypatch, tmp_path)
    db = app_module.get_db()
    db.execute(
        "INSERT INTO upload_history (id, project_id, filename, status, created_at) VALUES (?,?,?,?,?)",
        ("upload-1", "project-1", "source.txt", "awaiting_review", "now"),
    )
    db.commit()
    db.close()
    invalid_graph = {"nodes": [sample_graph["nodes"][0]], "edges": sample_graph["edges"]}
    monkeypatch.setattr(app_module, "get_graph_data", lambda project_id: {"nodes": [], "edges": []})

    response = app_module.app.test_client().post(
        "/api/projects/project-1/uploads/upload-1/confirm",
        json={"graph_data": invalid_graph},
    )

    assert response.status_code == 400
    assert "引用了不存在的节点" in response.json["error"]
