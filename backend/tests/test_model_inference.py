import io

from model_inference import ModelInferenceError, select_detection_method


def selectable_result():
    return {
        "predicted_label": "气孔",
        "class_scores": {"气孔": 0.6, "未焊透": 0.4},
        "diagnostics": {
            "image_model_scores": {"气孔": 0.1, "未焊透": 0.9},
            "base_model_scores": {
                "RF": {"气孔": 0.8, "未焊透": 0.2},
                "SVM": {"气孔": 0.3, "未焊透": 0.7},
                "KNN": {"气孔": 0.4, "未焊透": 0.6},
            },
        },
    }


def test_select_detection_method_projects_requested_scores():
    selected = select_detection_method(selectable_result(), "svm")
    assert selected["predicted_label"] == "未焊透"
    assert selected["class_scores"] == {"气孔": 0.3, "未焊透": 0.7}
    assert selected["detection_method"] == "svm"


def test_select_detection_method_rejects_unknown_method():
    try:
        select_detection_method(selectable_result(), "mystery")
    except ModelInferenceError as exc:
        assert exc.code == "unsupported_detection_method"
    else:
        raise AssertionError("unknown detection method should fail")


def test_model_status_reports_isolated_adapter(app_module):
    client = app_module.app.test_client()
    response = client.get("/api/diagnosis/model/status")
    assert response.status_code == 200
    assert response.get_json()["execution"] == "isolated_subprocess"


def test_inference_route_passes_uploaded_files_to_adapter(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda _pid: None)
    captured = {}

    def fake_inference(image_bytes, image_filename, sequence_bytes, sequence_filename):
        captured.update({
            "image": image_bytes,
            "image_name": image_filename,
            "sequence": sequence_bytes,
            "sequence_name": sequence_filename,
        })
        return {"predicted_label": "气孔", "class_scores": {"气孔": 0.8}}

    monkeypatch.setattr(app_module, "run_model_inference", fake_inference)
    response = app_module.app.test_client().post(
        "/api/projects/p1/diagnosis/infer",
        data={
            "image": (io.BytesIO(b"png"), "sample.png"),
            "sequence": (io.BytesIO(b"Current,Voltage,Sound\n1,2,3\n"), "sample.csv"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert response.get_json()["predicted_label"] == "气孔"
    assert captured["image_name"] == "sample.png"
    assert captured["sequence_name"] == "sample.csv"


def test_inference_route_requires_both_modalities(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda _pid: None)
    response = app_module.app.test_client().post(
        "/api/projects/p1/diagnosis/infer",
        data={"image": (io.BytesIO(b"png"), "sample.png")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "missing_model_input"


def test_prepare_continuous_record_creates_session(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda _pid: None)
    monkeypatch.setattr(
        app_module.continuous_records,
        "create",
        lambda signals, audio: {
            "continuous_session_id": "c1",
            "frame_count": 2,
            "frames": [{"position": 0, "frame_number": 0, "time_s": 0.2}],
        },
    )
    response = app_module.app.test_client().post(
        "/api/projects/p1/diagnosis/continuous/prepare",
        data={
            "signals": (io.BytesIO(b"npz"), "电流电压.npz"),
            "audio": (io.BytesIO(b"wav"), "音频.wav"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    assert response.get_json()["continuous_session_id"] == "c1"


def test_continuous_frame_inference_returns_waveform_and_prediction(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda _pid: None)

    class Record:
        def frame_input(self, position):
            assert position == 4
            return {
                "frame_number": 12,
                "frame_time_s": 1.25,
                "sequence_bytes": b"Current,Voltage,Sound\n1,2,3\n4,5,6\n",
                "waveform": {"time_ms": [-100, 100], "current_A": [1, 4], "voltage_V": [2, 5], "sound": [3, 6]},
            }

    monkeypatch.setattr(app_module.continuous_records, "get", lambda _session_id: Record())
    monkeypatch.setattr(
        app_module,
        "run_model_inference",
        lambda *_args: {"predicted_label": "焊偏", "class_scores": {"焊偏": 0.8}},
    )
    response = app_module.app.test_client().post(
        "/api/projects/p1/diagnosis/continuous/c1/infer",
        data={"image": (io.BytesIO(b"png"), "frame_000012.png"), "frame_position": "4"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert response.get_json()["frame_number"] == 12
    assert response.get_json()["prediction"]["predicted_label"] == "焊偏"
    assert response.get_json()["waveform"]["current_A"] == [1, 4]


def test_continuous_frame_inference_uses_selected_method(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "ensure_project_exists", lambda _pid: None)

    class Record:
        def frame_input(self, _position):
            return {
                "frame_number": 12,
                "frame_time_s": 1.25,
                "sequence_bytes": b"Current,Voltage,Sound\n1,2,3\n4,5,6\n",
                "waveform": {},
            }

    monkeypatch.setattr(app_module.continuous_records, "get", lambda _session_id: Record())
    monkeypatch.setattr(app_module, "run_model_inference", lambda *_args: selectable_result())
    response = app_module.app.test_client().post(
        "/api/projects/p1/diagnosis/continuous/c1/infer",
        data={
            "image": (io.BytesIO(b"png"), "frame_000012.png"),
            "frame_position": "4",
            "detection_method": "image",
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    prediction = response.get_json()["prediction"]
    assert prediction["predicted_label"] == "未焊透"
    assert prediction["detection_method"] == "image"
