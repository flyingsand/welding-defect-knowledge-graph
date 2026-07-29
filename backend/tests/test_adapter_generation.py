from pathlib import Path

import pytest


def checker_node(key="temperature_spike_checker"):
    return {
        "id": "checker-new",
        "label": "Checker",
        "name": "温度突增检查器",
        "properties": {
            "checker_key": key,
            "input_field": "temperature.value",
            "input_type": "float",
            "outputs": ["temperature.spike"],
            "implementation_spec": "检测温度是否异常突增并返回 0~1 严重度",
        },
    }


def test_signal_path_stays_inside_configured_root(app_module, monkeypatch, tmp_path):
    root = tmp_path / "signals"
    root.mkdir()
    script = root / "project_a" / "signals.py"
    script.parent.mkdir()
    script.write_text("# signal source\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "SIGNAL_SOURCE_ROOT", str(root))

    assert app_module.normalize_signal_code_path("project_a/signals.py") == "project_a/signals.py"
    for invalid in ("/tmp/signals.py", "../signals.py", "project_a/signals.txt"):
        with pytest.raises(app_module.GraphValidationError):
            app_module.normalize_signal_code_path(invalid)
    with pytest.raises(app_module.GraphValidationError):
        app_module.normalize_signal_code_path("missing.py")


def test_project_gets_an_independent_default_checker_script(app_module, monkeypatch, tmp_path):
    root = tmp_path / "signals"
    monkeypatch.setattr(app_module, "SIGNAL_SOURCE_ROOT", str(root))

    first = app_module.ensure_default_signal_script("project-1")
    second = app_module.ensure_default_signal_script("project-2")

    assert first == "projects/project-1/checkers.py"
    assert second == "projects/project-2/checkers.py"
    assert first != second
    assert (root / first).is_file()
    assert "Project Checker adapters" in (root / first).read_text(encoding="utf-8")


def test_signal_source_picker_lists_only_python_files_inside_root(
    app_module, monkeypatch, tmp_path
):
    root = tmp_path / "signals"
    (root / "project-a").mkdir(parents=True)
    (root / "project-a" / "checkers.py").write_text("# checker\n", encoding="utf-8")
    (root / "project-a" / "notes.txt").write_text("notes\n", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("# outside\n", encoding="utf-8")
    (root / "linked.py").symlink_to(outside)
    monkeypatch.setattr(app_module, "SIGNAL_SOURCE_ROOT", str(root))

    assert app_module.list_signal_source_files() == ["project-a/checkers.py"]


def test_checker_todos_survive_review_close_and_clear_only_confirmed_nodes(
    app_module, monkeypatch, tmp_path
):
    monkeypatch.setattr(app_module, "DB_PATH", str(tmp_path / "todos.db"))
    monkeypatch.setattr(app_module, "SIGNAL_SOURCE_ROOT", str(tmp_path / "signals"))
    app_module.init_db()
    db = app_module.get_db()
    db.execute(
        "INSERT INTO projects (id, name, created_at, updated_at) VALUES (?,?,?,?)",
        ("project-1", "Project", "now", "now"),
    )
    db.commit()
    db.close()

    first = checker_node()
    first["adapter_code_path"] = "projects/project-1/checkers.py"
    first["adapter_preview"] = "# adapter one"
    second = checker_node("temperature_drop_checker")
    second["id"] = "checker-second"
    second["name"] = "温度下降检查器"
    second["adapter_preview"] = "# adapter two"
    graph = {"nodes": [first, second], "edges": []}

    assert app_module.save_checker_todos("project-1", "upload-1", graph) == 2
    assert {item["checker_key"] for item in app_module.list_checker_todos("project-1")} == {
        "temperature_spike_checker", "temperature_drop_checker",
    }

    app_module.delete_confirmed_checker_todos(
        "project-1", "upload-1", {"nodes": [first], "edges": []}
    )
    remaining = app_module.list_checker_todos("project-1")
    assert [item["checker_key"] for item in remaining] == ["temperature_drop_checker"]
    app_module.delete_checker_todo("project-1", remaining[0]["id"])
    assert app_module.list_checker_todos("project-1") == []


def test_normalized_detection_method_creates_checker_todo(
    app_module, monkeypatch, tmp_path
):
    monkeypatch.setattr(app_module, "DB_PATH", str(tmp_path / "normalized-todos.db"))
    app_module.init_db()
    db = app_module.get_db()
    db.execute(
        "INSERT INTO projects (id, name, created_at, updated_at) VALUES (?,?,?,?)",
        ("project-1", "Project", "now", "now"),
    )
    db.commit()
    db.close()

    graph = app_module.load_graph_json(
        '{"nodes":['
        '{"id":"data","label":"DataType","name":"图像","properties":{}},'
        '{"id":"method","label":"DetectionMethod","name":"图像灰度特征提取",'
        '"properties":{"checker_key":"image_gray_feature","input_field":"image.pixels",'
        '"input_type":"json","outputs":["image.gray_feature"],'
        '"implementation_spec":"计算图像灰度特征并返回严重度"}},'
        '{"id":"feature","label":"Feature","name":"图像灰度特征",'
        '"properties":{"accepted_signals":["image.gray_feature"]}}'
        '],"edges":['
        '{"source":"method","target":"data","type":"USES_MODALITY","properties":{}},'
        '{"source":"method","target":"feature","type":"CAN_DETECT","properties":{}}'
        ']}'
    )
    assert next(node for node in graph["nodes"] if node["id"] == "method")["label"] == "Checker"
    assert app_module.save_checker_todos("project-1", "upload-1", graph) == 1
    assert app_module.list_checker_todos("project-1")[0]["checker_key"] == "image_gray_feature"


def test_registered_checker_reference_does_not_create_todo_or_adapter(
    app_module, monkeypatch, tmp_path
):
    monkeypatch.setattr(app_module, "DB_PATH", str(tmp_path / "registered-reference.db"))
    app_module.init_db()
    graph = {
        "nodes": [{
            "id": "checker-reference",
            "label": "Checker",
            "name": "电压范围检查器",
            "properties": {
                "checker_key": "voltage_range",
                "input_field": "voltage.value",
                "input_type": "float",
                "outputs": ["untrusted.output"],
                "implementation_spec": "",
            },
        }],
        "edges": [],
    }
    app_module.validate_ai_checker_nodes(graph["nodes"])
    properties = graph["nodes"][0]["properties"]
    assert properties["registered_checker_reference"] is True
    assert properties["outputs"] == ["voltage.low", "voltage.high"]
    assert app_module.save_checker_todos("project-1", "upload-1", graph) == 0
    app_module.add_adapter_previews("project-1", graph)
    assert "adapter_preview" not in graph["nodes"][0]


def test_ai_checker_metadata_is_structured_and_unique(app_module):
    node = checker_node()
    app_module.validate_ai_checker_nodes([node])
    assert node["properties"]["input_type"] == "float"

    duplicate = checker_node()
    duplicate["id"] = "checker-duplicate"
    with pytest.raises(app_module.GraphValidationError) as exc:
        app_module.validate_ai_checker_nodes([node, duplicate])
    assert exc.value.code == "duplicate_checker_key"


def test_ai_checker_requires_typed_input_and_output_routing(app_module):
    node = checker_node()
    graph = {
        "nodes": [
            {"id": "data-temperature", "label": "DataType", "name": "温度", "properties": {}},
            node,
            {"id": "feature-spike", "label": "Feature", "name": "温度突增", "properties": {}},
        ],
        "edges": [
            {
                "source": "data-temperature", "target": node["id"],
                "type": "FEEDS_CHECKER", "properties": {},
            },
            {
                "source": node["id"], "target": "feature-spike",
                "type": "SIGNALS_TO", "properties": {},
            },
        ],
    }
    normalized = app_module.normalize_graph_data(graph, validate_checker_candidates=True)
    assert len(normalized["edges"]) == 2

    graph["edges"] = graph["edges"][:1]
    with pytest.raises(app_module.GraphValidationError) as exc:
        app_module.normalize_graph_data(graph, validate_checker_candidates=True)
    assert exc.value.code == "invalid_checker_routing"


def test_ai_checker_cannot_only_connect_to_defect_without_explicit_direct_output(app_module):
    node = checker_node()
    graph = {
        "nodes": [
            {"id": "data-temperature", "label": "DataType", "name": "温度", "properties": {}},
            node,
            {"id": "defect", "label": "WeldingDefect", "name": "烧穿", "properties": {}},
        ],
        "edges": [
            {
                "source": "data-temperature", "target": node["id"],
                "type": "FEEDS_CHECKER", "properties": {},
            },
            {
                "source": node["id"], "target": "defect",
                "type": "SIGNALS_TO", "properties": {},
            },
        ],
    }
    with pytest.raises(app_module.GraphValidationError) as exc:
        app_module.normalize_graph_data(graph, validate_checker_candidates=True)
    assert exc.value.code == "checker_requires_intermediate_node"

    node["properties"]["direct_defect_output"] = True
    normalized = app_module.normalize_graph_data(graph, validate_checker_candidates=True)
    assert normalized["edges"][1]["target"] == "defect"


def test_managed_adapter_is_idempotent_and_compiles(app_module, monkeypatch, tmp_path):
    root = tmp_path / "signals"
    root.mkdir()
    script = root / "signals.py"
    script.write_text("EXISTING_VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "SIGNAL_SOURCE_ROOT", str(root))
    node = checker_node()

    app_module.write_adapter("project-1", node, "signals.py")
    first = script.read_text(encoding="utf-8")
    app_module.write_adapter("project-1", node, "signals.py")
    second = script.read_text(encoding="utf-8")

    assert first == second
    assert second.count(">>> KG_ADAPTER:project-1:temperature_spike_checker") == 1
    assert "EXISTING_VALUE = 1" in second
    assert "value = float(value)" in second
    assert "raise NotImplementedError" in second
    compile(second, str(script), "exec")


def test_adapter_preview_contains_no_ai_supplied_source(app_module):
    node = checker_node()
    node["properties"]["adapter_source"] = "import os; os.system('false')"
    source = app_module.build_adapter_source("project-1", node)
    assert "os.system" not in source
    assert "@checker(" in source
