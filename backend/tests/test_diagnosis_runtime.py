import pytest

from diagnosis_engine import diagnose_from_graph
from diagnosis_runtime import (
    DiagnosisInputError,
    DiagnosisPolicy,
    DiagnosisSessionRegistry,
    normalize_classification,
)


def prediction(label="气孔", score=0.8):
    scores = {"正常": 0.1, "未焊透": 0.02, "焊漏": 0.04, "焊偏": 0.04, "气孔": 0.04}
    scores[label] = score
    return {
        "predicted_label": label,
        "class_scores": scores,
        "score_semantics": "uncalibrated",
    }


def test_current_v2_prediction_is_normalized_without_alias_confusion():
    result = normalize_classification(prediction("焊漏", 0.7))
    assert result["category"] == "BURN_THROUGH"
    assert result["class_scores"]["INCOMPLETE_PENETRATION"] == 0.02
    assert result["diagnosable"] is True


def test_incomplete_penetration_is_not_mapped_to_lack_of_fusion():
    result = normalize_classification(prediction("未焊透", 0.7))
    assert result["category"] == "INCOMPLETE_PENETRATION"
    assert result["diagnosable"] is True


def test_consecutive_images_trigger_once_and_normal_images_close_event():
    registry = DiagnosisSessionRegistry(DiagnosisPolicy(3, 2, 0.5))
    session = registry.create("p1", {}, session_id="s1")
    for index in range(2):
        result = session.process(f"a-{index}", normalize_classification(prediction()))
        assert result["new_event"] is None
    triggered = session.process("a-2", normalize_classification(prediction()))
    assert triggered["new_event"]["category"] == "POROSITY"
    repeated = session.process("a-3", normalize_classification(prediction()))
    assert repeated["new_event"] is None
    assert repeated["state"]["active_event"]["category"] == "POROSITY"

    first_normal = session.process("n-1", normalize_classification(prediction("正常", 0.9)))
    assert first_normal["closed_event"] is None
    second_normal = session.process("n-2", normalize_classification(prediction("正常", 0.9)))
    assert second_normal["closed_event"]["status"] == "closed"
    assert second_normal["state"]["active_event"] is None


def test_low_score_resets_but_category_change_still_counts_as_anomaly():
    session = DiagnosisSessionRegistry(DiagnosisPolicy(2, 2, 0.6)).create("p1", {})
    session.process("1", normalize_classification(prediction("气孔", 0.8)))
    low = session.process("2", normalize_classification(prediction("气孔", 0.4)))
    assert low["accepted_for_counting"] is False
    assert low["state"]["candidate"]["count"] == 0
    session.process("3", normalize_classification(prediction("气孔", 0.8)))
    changed = session.process("4", normalize_classification(prediction("焊偏", 0.8)))
    assert changed["new_event"] is not None
    assert changed["new_event"]["low_confidence"] is True
    assert changed["new_event"]["window_frame_ids"] == ["3", "4"]


def test_alternating_defect_classes_trigger_one_aggregated_alarm():
    session = DiagnosisSessionRegistry(DiagnosisPolicy(5, 2, 0)).create("p1", {})
    labels = ["气孔", "未焊透", "气孔", "未焊透", "气孔"]
    results = [
        session.process(str(index), normalize_classification(prediction(label, 0.8)))
        for index, label in enumerate(labels)
    ]
    event = results[-1]["new_event"]
    assert event["category"] == "POROSITY"
    assert event["window_frame_ids"] == ["0", "1", "2", "3", "4"]
    assert event["trigger_score"] > event["aggregated_scores"]["INCOMPLETE_PENETRATION"]


def test_duplicate_frame_is_idempotent():
    session = DiagnosisSessionRegistry(DiagnosisPolicy(2, 2, 0)).create("p1", {})
    first = session.process("same", normalize_classification(prediction()))
    replay = session.process("same", normalize_classification(prediction()))
    assert first["state"]["processed_images"] == 1
    assert replay["state"]["processed_images"] == 1
    assert replay["idempotent_replay"] is True


def test_invalid_score_is_rejected():
    with pytest.raises(DiagnosisInputError, match="0 到 1"):
        normalize_classification(prediction(score=1.2))


def test_diagnosis_engine_scores_reviewed_multi_step_path():
    graph = {
        "nodes": [
            {"id": "c1", "label": "AbnormalCondition", "name": "电压过大", "properties": {"field": "process.voltage", "operator": "gt", "value": 25, "review_status": "reviewed"}},
            {"id": "m1", "label": "Mechanism", "name": "热输入过高", "properties": {"review_status": "reviewed"}},
            {"id": "d1", "label": "DefectType", "name": "烧穿", "properties": {"code": "BURN_THROUGH", "review_status": "reviewed"}},
            {"id": "case1", "label": "HistoricalCase", "name": "案例一", "properties": {"review_status": "reviewed"}},
        ],
        "edges": [
            {"source": "c1", "target": "m1", "type": "CONTRIBUTES_TO", "properties": {"weight": 0.8, "review_status": "reviewed"}},
            {"source": "m1", "target": "d1", "type": "CONTRIBUTES_TO", "properties": {"weight": 0.9, "review_status": "reviewed"}},
            {"source": "case1", "target": "d1", "type": "CONFIRMED", "properties": {"review_status": "reviewed"}},
        ],
    }
    result = diagnose_from_graph(graph, "BURN_THROUGH", {"process": {"voltage": 28}})
    assert result["status"] == "matched"
    assert result["cause_candidates"][0]["title"] == "电压过大"
    assert result["cause_candidates"][0]["matched_conditions"] == ["电压过大"]
    assert result["similar_cases"][0]["name"] == "案例一"


def test_diagnosis_engine_marks_legacy_graph_candidates_for_review():
    graph = {
        "nodes": [
            {"id": "cause", "label": "ProcessFactor", "name": "保护气体不足", "properties": {}},
            {"id": "legacy", "label": "WeldingDefect", "name": "气孔", "properties": {}},
            {"id": "sample", "label": "Sample", "name": "气孔案例", "properties": {}},
        ],
        "edges": [
            {"source": "cause", "target": "legacy", "type": "MAY_CAUSE", "properties": {}},
            {"source": "sample", "target": "legacy", "type": "BELONGS_TO", "properties": {}},
        ],
    }
    result = diagnose_from_graph(graph, "POROSITY", {})
    assert result["status"] == "matched"
    assert result["knowledge_schema"] == "legacy_compatibility"
    assert result["cause_candidates"][0]["title"] == "保护气体不足"
    assert result["similar_cases"][0]["name"] == "气孔案例"
    assert "人工复核" in result["review_warning"]


def test_diagnosis_session_averages_observed_context_over_trigger_window():
    session = DiagnosisSessionRegistry(DiagnosisPolicy(2, 2, 0)).create("p1", {})
    session.process("1", normalize_classification(prediction()), {"process": {"voltage": 20}})
    result = session.process(
        "2", normalize_classification(prediction()), {"process": {"voltage": 30}}
    )
    assert result["new_event"]["observed_context"]["process"]["voltage"] == 25


def test_diagnosis_routes_accept_current_v2_json(app_module, monkeypatch):
    project_id = "diagnosis-route-project"
    session_id = "diagnosis-route-session"
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda _pid: None)
    monkeypatch.setattr(app_module, "get_graph_data", lambda _pid: {"nodes": [], "edges": []})
    client = app_module.app.test_client()
    created = client.post(
        f"/api/projects/{project_id}/diagnosis/sessions",
        json={"session_id": session_id, "policy": {"consecutive_anomaly_images": 2}},
    )
    assert created.status_code == 201
    first = client.post(
        f"/api/projects/{project_id}/diagnosis/sessions/{session_id}/frames",
        json={"frame_id": "1", "prediction": prediction()},
    )
    assert first.status_code == 200
    assert first.get_json()["new_event"] is None
    second = client.post(
        f"/api/projects/{project_id}/diagnosis/sessions/{session_id}/frames",
        json={"frame_id": "2", "prediction": prediction()},
    )
    body = second.get_json()
    assert body["new_event"]["category"] == "POROSITY"
    assert body["diagnosis"]["status"] == "knowledge_unavailable"
    assert client.delete(f"/api/projects/{project_id}/diagnosis/sessions/{session_id}").status_code == 200


def test_frame_route_rejects_unknown_model_class(app_module, monkeypatch):
    project_id = "unknown-class-project"
    session_id = "unknown-class-session"
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda _pid: None)
    client = app_module.app.test_client()
    assert client.post(
        f"/api/projects/{project_id}/diagnosis/sessions", json={"session_id": session_id}
    ).status_code == 201
    response = client.post(
        f"/api/projects/{project_id}/diagnosis/sessions/{session_id}/frames",
        json={"frame_id": "1", "prediction": {"predicted_label": "新缺陷", "class_scores": {"新缺陷": 1}}},
    )
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "unsupported_class"
    client.delete(f"/api/projects/{project_id}/diagnosis/sessions/{session_id}")
