import json
import threading
import time
import uuid

import pytest


def assert_generated_graph_matches(result, expected):
    assert [(node["name"], node["label"], node.get("properties", {})) for node in result["nodes"]] == [
        (node["name"], node["label"], node.get("properties", {})) for node in expected["nodes"]
    ]
    result_ids = {node["id"] for node in result["nodes"]}
    assert len(result_ids) == len(result["nodes"])
    for node_id in result_ids:
        assert node_id.startswith("node_")
        uuid.UUID(node_id.removeprefix("node_"))
    assert all(edge["source"] in result_ids and edge["target"] in result_ids for edge in result["edges"])
    assert [edge["type"] for edge in result["edges"]] == [edge["type"] for edge in expected["edges"]]


def test_get_llm_config_requires_api_key(app_module, monkeypatch):
    for name in (
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "DEEPSEEK_BASE_URL",
        "OPENAI_BASE_URL",
        "DEEPSEEK_MODEL",
        "OPENAI_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY 未配置"):
        app_module.get_llm_config()


def test_get_llm_config_uses_deepseek_defaults(app_module, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)

    api_key, base_url, model = app_module.get_llm_config()

    assert api_key == "test-key"
    assert base_url == "https://api.deepseek.com"
    assert model == "deepseek-v4-flash"


def test_get_llm_config_accepts_openai_compatible_config(app_module, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_BASE_URL", raising=False)
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-compatible-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.test/v1")
    monkeypatch.setenv("OPENAI_MODEL", "custom-model")

    assert app_module.get_llm_config() == (
        "openai-compatible-key",
        "https://example.test/v1",
        "custom-model",
    )


def test_get_llm_config_accepts_request_overrides(app_module, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "env-key")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://env.example")
    monkeypatch.setenv("DEEPSEEK_MODEL", "env-model")

    assert app_module.get_llm_config({
        "api_key": "request-key",
        "base_url": "https://request.example",
        "model": "request-model",
    }) == (
        "request-key",
        "https://request.example",
        "request-model",
    )


def test_extraction_prompt_has_no_fixed_node_or_edge_limit(app_module):
    system_prompt, _ = app_module.build_extraction_prompts("气孔可通过视觉检测识别。")

    assert "最多返回" not in system_prompt
    assert "12 个节点" not in system_prompt
    assert "18 条关系" not in system_prompt
    assert "相同概念只创建一个节点" in system_prompt
    assert "当前输入只是文档的一小块" in system_prompt


def test_extract_entities_success_on_first_attempt(
    app_module, monkeypatch, sample_graph, sample_graph_json
):
    calls = []

    def fake_request(client, model, text, schema_def=None, repair_instruction=None):
        calls.append({"text": text, "repair_instruction": repair_instruction})
        return sample_graph_json

    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", fake_request)

    assert_generated_graph_matches(app_module.extract_entities_with_llm("气孔可通过视觉检测识别。"), sample_graph)
    assert len(calls) == 1
    assert calls[0]["repair_instruction"] is None


def test_extract_entities_repairs_bad_json(
    app_module, monkeypatch, sample_graph, sample_graph_json
):
    calls = []

    def fake_request(client, model, text, schema_def=None, repair_instruction=None):
        calls.append({"text": text, "repair_instruction": repair_instruction})
        return "not json"

    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", fake_request)
    monkeypatch.setattr(app_module, "request_json_repair", lambda client, model, content, error: sample_graph_json)

    assert_generated_graph_matches(app_module.extract_entities_with_llm("气孔可通过视觉检测识别。"), sample_graph)
    assert len(calls) == 1


def test_extract_entities_retries_with_validation_guidance(
    app_module, monkeypatch, sample_graph, sample_graph_json
):
    responses = iter(['{"nodes": []}', sample_graph_json])
    calls = []

    def fake_request(client, model, text, schema_def=None, repair_instruction=None):
        calls.append({"text": text, "repair_instruction": repair_instruction})
        return next(responses)

    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", fake_request)

    assert_generated_graph_matches(app_module.extract_entities_with_llm("气孔可通过视觉检测识别。"), sample_graph)
    assert len(calls) == 2
    assert calls[0]["repair_instruction"] is None
    assert "校验失败" in calls[1]["repair_instruction"]


def test_extract_entities_raises_after_unrecoverable_validation_failure(app_module, monkeypatch):
    def fake_request(client, model, text, schema_def=None, repair_instruction=None):
        return '{"nodes": []}'

    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", fake_request)

    with pytest.raises(RuntimeError, match="AI 抽取失败.*缺少 nodes 或 edges"):
        app_module.extract_entities_with_llm("气孔可通过视觉检测识别。")


def test_request_graph_extraction_raises_when_finish_reason_is_length(app_module):
    class FakeChoice:
        finish_reason = "length"

        class message:
            content = '{"nodes": [], "edges": []}'

    class FakeResponse:
        choices = [FakeChoice()]

    class FakeCompletions:
        def create(self, **kwargs):
            return FakeResponse()

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    with pytest.raises(app_module.LLMTruncatedError, match="被截断") as exc_info:
        app_module.request_graph_extraction(FakeClient(), "fake-model", "气孔文本")
    assert exc_info.value.partial_content == '{"nodes": [], "edges": []}'


def test_deepseek_v4_json_request_disables_thinking(app_module):
    assert app_module.structured_llm_request_options("deepseek-v4-flash") == {
        "extra_body": {"thinking": {"type": "disabled"}}
    }
    assert app_module.structured_llm_request_options("custom-model") == {}

    captured = {}

    class FakeChoice:
        finish_reason = "stop"

        class message:
            content = '{"nodes": [], "edges": []}'

    class FakeResponse:
        choices = [FakeChoice()]

    class FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return FakeResponse()

    class FakeClient:
        class chat:
            completions = FakeCompletions()

    app_module.request_graph_extraction(
        FakeClient(), "deepseek-v4-flash", "气孔文本"
    )

    assert captured["extra_body"] == {"thinking": {"type": "disabled"}}


def test_truncated_chunk_is_bisected_only_once(
    app_module, monkeypatch, sample_graph_json
):
    calls = []

    def fake_request(client, model, text, schema_def=None, repair_instruction=None):
        calls.append(text)
        if "截断兜底" not in text:
            raise app_module.LLMTruncatedError("AI 返回内容被截断", "partial")
        return sample_graph_json

    monkeypatch.setenv("LLM_CHUNK_CHARS", "1200")
    monkeypatch.setenv("LLM_CHUNK_OVERLAP_CHARS", "120")
    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", fake_request)

    result = app_module.extract_entities_with_llm("焊" * 1000)

    assert result["nodes"]
    assert len(calls) == 3
    assert sum("截断兜底" in text for text in calls) == 2


def test_failed_fallback_child_skips_only_its_original_chunk(
    app_module, monkeypatch
):
    def graph_json(node_id, name):
        return json.dumps({
            "nodes": [{"id": node_id, "label": "Feature", "name": name, "properties": {}}],
            "edges": [],
        }, ensure_ascii=False)

    def fake_request(client, model, text, schema_def=None, repair_instruction=None):
        if "分块 1/2" in text and "截断兜底" not in text:
            raise app_module.LLMTruncatedError("AI 返回内容被截断")
        if "分块 1/2，截断兜底 2/2" in text:
            raise app_module.LLMTruncatedError("AI 返回内容被截断")
        if "分块 2/2" in text:
            return graph_json("feature_second", "第二块特征")
        return graph_json("feature_fallback", "不应保留的兜底特征")

    monkeypatch.setenv("LLM_CHUNK_CHARS", "1000")
    monkeypatch.setenv("LLM_CHUNK_OVERLAP_CHARS", "0")
    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", fake_request)

    result = app_module.extract_entities_with_llm("焊" * 2000)

    assert [node["name"] for node in result["nodes"]] == ["第二块特征"]


def test_all_chunks_truncate_after_single_fallback(app_module, monkeypatch):
    calls = []

    def always_truncated(client, model, text, schema_def=None, repair_instruction=None):
        calls.append(text)
        raise app_module.LLMTruncatedError("AI 返回内容被截断")

    monkeypatch.setenv("LLM_CHUNK_CHARS", "1000")
    monkeypatch.setenv("LLM_CHUNK_OVERLAP_CHARS", "0")
    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", always_truncated)

    with pytest.raises(RuntimeError, match="所有文档分块"):
        app_module.extract_entities_with_llm("焊" * 2000)
    assert len(calls) == 6


def test_extract_entities_drops_edges_that_reference_missing_nodes(app_module, monkeypatch):
    bad_edge_json = (
        '{"nodes": ['
        '{"id": "defect_porosity", "label": "WeldingDefect", "name": "气孔", "properties": {}}'
        '], "edges": ['
        '{"source": "defect_porosity", "target": "missing_feature", "type": "HAS_FEATURE", "properties": {}}'
        ']}'
    )

    def fake_request(client, model, text, schema_def=None, repair_instruction=None):
        return bad_edge_json

    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", fake_request)

    result = app_module.extract_entities_with_llm("气孔具有圆形孔洞特征。")

    assert len(result["nodes"]) == 1
    assert result["edges"] == []


def test_split_text_chunks_uses_overlap(app_module):
    chunks = app_module.split_text_chunks("abcdefghij", chunk_chars=4, overlap_chars=1, max_chunks=10)

    assert chunks == ["abcd", "defg", "ghij"]


def test_split_text_chunks_raises_before_dropping_document_tail(app_module):
    with pytest.raises(ValueError, match="最大分块容量"):
        app_module.split_text_chunks("abcdefghij", chunk_chars=3, overlap_chars=0, max_chunks=2)


def test_split_text_chunks_prefers_paragraph_boundary(app_module):
    text = "甲" * 800 + "\n\n" + "乙" * 800
    chunks = app_module.split_text_chunks(text, chunk_chars=1000, overlap_chars=0, max_chunks=3)

    assert chunks == ["甲" * 800 + "\n\n", "乙" * 800]


def test_default_chunking_covers_report_sized_text(app_module):
    text = "焊" * 4534
    chunks = app_module.split_text_chunks(text)

    assert len(chunks) == 5
    assert all(len(chunk) <= 1200 for chunk in chunks)
    assert chunks[0].startswith(text[:100])
    assert chunks[-1].endswith(text[-100:])


def test_merge_graph_data_deduplicates_nodes_and_edges(app_module):
    graph_one = {
        "nodes": [
            {"id": "defect_porosity", "label": "WeldingDefect", "name": "气孔", "properties": {}},
            {"id": "feature_round_hole", "label": "Feature", "name": "圆形孔洞", "properties": {}},
        ],
        "edges": [
            {
                "source": "defect_porosity",
                "target": "feature_round_hole",
                "type": "HAS_FEATURE",
                "properties": {},
            }
        ],
    }
    graph_two = {
        "nodes": [
            {
                "id": "defect_porosity",
                "label": "WeldingDefect",
                "name": "气孔",
                "properties": {"description": "孔洞类缺陷"},
            },
            {"id": "method_visual", "label": "DetectionMethod", "name": "视觉检测", "properties": {}},
        ],
        "edges": [
            {
                "source": "defect_porosity",
                "target": "feature_round_hole",
                "type": "HAS_FEATURE",
                "properties": {},
            },
            {
                "source": "method_visual",
                "target": "defect_porosity",
                "type": "CAN_DETECT",
                "properties": {},
            },
        ],
    }

    merged = app_module.merge_graph_data([graph_one, graph_two])

    assert len(merged["nodes"]) == 3
    assert len(merged["edges"]) == 2
    assert merged["nodes"][0]["properties"]["description"] == "孔洞类缺陷"


def test_merge_graph_data_merges_domain_aliases_and_rewrites_edges(app_module):
    graph = {
        "nodes": [
            {"id": "defect_porosity", "label": "WeldingDefect", "name": "气孔", "properties": {}},
            {"id": "porosity", "label": "WeldingDefect", "name": "porosity", "properties": {"source": "en"}},
            {"id": "method_multimodal", "label": "DetectionMethod", "name": "多模态融合检测", "properties": {}},
            {"id": "method_multi_modal_fusion", "label": "DetectionMethod", "name": "multi-modal fusion", "properties": {}},
            {"id": "feature_auc", "label": "Feature", "name": "AUC", "properties": {}},
            {"id": "auc_metric", "label": "Feature", "name": "AUC指标", "properties": {}},
        ],
        "edges": [
            {"source": "method_multimodal", "target": "defect_porosity", "type": "CAN_DETECT", "properties": {}},
            {"source": "method_multi_modal_fusion", "target": "porosity", "type": "CAN_DETECT", "properties": {}},
            {"source": "method_multimodal", "target": "feature_auc", "type": "HAS_FEATURE", "properties": {}},
            {"source": "method_multi_modal_fusion", "target": "auc_metric", "type": "HAS_FEATURE", "properties": {}},
        ],
    }

    merged = app_module.merge_graph_data([graph])
    node_ids = {node["id"] for node in merged["nodes"]}

    assert node_ids == {"defect_porosity", "method_multimodal", "feature_auc"}
    assert len(merged["edges"]) == 2
    assert all(edge["source"] in node_ids and edge["target"] in node_ids for edge in merged["edges"])


def test_merge_graph_data_does_not_merge_different_labels(app_module):
    graph = {
        "nodes": [
            {"id": "porosity", "label": "WeldingDefect", "name": "porosity", "properties": {}},
            {"id": "sample_porosity", "label": "Sample", "name": "Porosity Sample", "properties": {}},
        ],
        "edges": [
            {"source": "sample_porosity", "target": "porosity", "type": "BELONGS_TO", "properties": {}},
        ],
    }

    merged = app_module.merge_graph_data([graph])

    assert len(merged["nodes"]) == 2
    assert {node["label"] for node in merged["nodes"]} == {"WeldingDefect", "Sample"}
    assert len(merged["edges"]) == 1


def test_merge_demo_graph_reduces_duplicates(app_module):
    from welding_demo import WELDING_MERGE_DEMO_GRAPH

    merged = app_module.merge_graph_data([WELDING_MERGE_DEMO_GRAPH])

    assert len(merged["nodes"]) < len(WELDING_MERGE_DEMO_GRAPH["nodes"])
    assert len(merged["edges"]) < len(WELDING_MERGE_DEMO_GRAPH["edges"])
    app_module.normalize_graph_data(merged)


def test_llm_merge_groups_filter_invalid_suggestions(app_module):
    graph = {
        "nodes": [
            {"id": "defect_porosity", "label": "WeldingDefect", "name": "气孔", "properties": {}},
            {"id": "defect_pore", "label": "WeldingDefect", "name": "孔洞缺陷", "properties": {}},
            {"id": "sample_porosity", "label": "Sample", "name": "Porosity Sample", "properties": {}},
            {"id": "feature_auc", "label": "Feature", "name": "AUC", "properties": {}},
        ],
        "edges": [],
    }
    content = (
        '{"groups": ['
        '{"node_ids": ["defect_porosity", "defect_pore"], "reason": "同义缺陷"},'
        '{"node_ids": ["sample_porosity", "feature_auc"], "reason": "跨类型"},'
        '{"node_ids": ["feature_auc", "missing"], "reason": "不存在节点"}'
        ']}'
    )

    groups, skipped = app_module.load_llm_merge_groups(content, graph)

    assert groups == [{"node_ids": ["defect_porosity", "defect_pore"], "reason": "同义缺陷"}]
    assert len(skipped) == 2
    assert skipped[0]["reason"] == "跨实体类型合并被拒绝"
    assert skipped[1]["reason"] == "包含不存在节点"


def test_merge_graph_data_with_llm_groups_rewrites_and_deduplicates_edges(app_module):
    graph = {
        "nodes": [
            {"id": "defect_porosity", "label": "WeldingDefect", "name": "气孔", "properties": {"cn": True}},
            {"id": "defect_pore", "label": "WeldingDefect", "name": "孔洞缺陷", "properties": {"alias": True}},
            {"id": "method_visual", "label": "DetectionMethod", "name": "视觉检测", "properties": {}},
        ],
        "edges": [
            {"source": "method_visual", "target": "defect_porosity", "type": "CAN_DETECT", "properties": {}},
            {"source": "method_visual", "target": "defect_pore", "type": "CAN_DETECT", "properties": {}},
            {"source": "defect_porosity", "target": "defect_pore", "type": "RELATED_TO", "properties": {}},
        ],
    }
    groups = [{"node_ids": ["defect_porosity", "defect_pore"], "reason": "同一气孔概念"}]

    merged = app_module.merge_graph_data_with_groups(graph, groups)

    node_by_id = {node["id"]: node for node in merged["nodes"]}
    assert set(node_by_id) == {"defect_porosity", "method_visual"}
    assert node_by_id["defect_porosity"]["properties"]["merged_from"] == [
        "defect_porosity",
        "defect_pore",
    ]
    assert node_by_id["defect_porosity"]["properties"]["llm_merge_reason"] == "同一气孔概念"
    assert merged["edges"] == [
        {
            "source": "method_visual",
            "target": "defect_porosity",
            "type": "CAN_DETECT",
            "properties": {},
        }
    ]


def test_preview_merge_with_llm_does_not_modify_graph(app_module, monkeypatch, tmp_path):
    graph = {
        "nodes": [
            {"id": "defect_porosity", "label": "WeldingDefect", "name": "气孔", "properties": {}},
            {"id": "defect_pore", "label": "WeldingDefect", "name": "孔洞缺陷", "properties": {}},
        ],
        "edges": [],
    }
    app_module.DB_PATH = str(tmp_path / "test.db")
    app_module.init_db()

    monkeypatch.setattr(app_module, "get_graph_data", lambda project_id: graph)
    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(
        app_module,
        "request_llm_node_merge_groups",
        lambda client, model, current_graph: (
            '{"groups": [{"node_ids": ["defect_porosity", "defect_pore"], "reason": "同义"}]}'
        ),
    )
    monkeypatch.setattr(app_module, "clear_project_graph", lambda project_id: pytest.fail("preview cleared graph"))
    monkeypatch.setattr(app_module, "insert_graph_data", lambda *args: pytest.fail("preview inserted graph"))

    result = app_module.preview_project_graph_merge_with_llm("project-1", {"api_key": "key"})

    assert result["before_node_count"] == 2
    assert result["suggested_group_count"] == 1
    assert result["skipped_group_count"] == 0
    assert result["groups"][0]["nodes"][0]["name"] == "气孔"
    assert result["status"] == "awaiting_review"


def test_confirm_merge_revalidates_and_is_one_time(app_module, monkeypatch, tmp_path):
    graph = {
        "nodes": [
            {"id": "a", "label": "Defect", "name": "A", "properties": {"description": "A description"}},
            {"id": "b", "label": "Defect", "name": "B", "properties": {}},
            {"id": "c", "label": "Defect", "name": "C", "properties": {"description": "C description"}},
        ],
        "edges": [],
    }
    app_module.DB_PATH = str(tmp_path / "test.db")
    app_module.init_db()
    db = app_module.get_db()
    db.execute(
        "INSERT INTO merge_reviews (id, project_id, groups_json, status, created_at) VALUES (?,?,?,?,?)",
        ("review-1", "project-1", json.dumps([{"node_ids": ["a", "b", "c"], "reason": "same"}]), "pending", "now"),
    )
    db.commit()
    db.close()
    inserted = {}
    monkeypatch.setattr(app_module, "get_graph_data", lambda project_id: graph)
    monkeypatch.setattr(app_module, "clear_project_graph", lambda project_id: inserted.setdefault("cleared", project_id))
    monkeypatch.setattr(app_module, "insert_graph_data", lambda project_id, data: inserted.setdefault("graph", data))

    result = app_module.confirm_project_graph_merge(
        "project-1", "review-1", [{"node_ids": ["c", "a"], "reason": "tampered"}]
    )
    assert result["merged_group_count"] == 1
    assert inserted["graph"]["nodes"][0]["id"] == "c"
    assert inserted["graph"]["nodes"][0]["name"] == "C"
    assert inserted["graph"]["nodes"][0]["properties"]["description"] == "C description"
    assert inserted["graph"]["nodes"][0]["properties"]["llm_merge_reason"] == "same"
    with pytest.raises(RuntimeError, match="已确认"):
        app_module.confirm_project_graph_merge("project-1", "review-1", [{"node_ids": ["c", "a"]}])


def test_confirm_merge_rejects_tampering_and_cross_label(app_module, monkeypatch, tmp_path):
    graph = {
        "nodes": [
            {"id": "a", "label": "Defect", "name": "A", "properties": {}},
            {"id": "b", "label": "Method", "name": "B", "properties": {}},
            {"id": "x", "label": "Defect", "name": "X", "properties": {}},
        ], "edges": [],
    }
    app_module.DB_PATH = str(tmp_path / "test.db")
    app_module.init_db()
    db = app_module.get_db()
    for review_id in ("tamper", "cross"):
        db.execute(
            "INSERT INTO merge_reviews (id, project_id, groups_json, status, created_at) VALUES (?,?,?,?,?)",
            (review_id, "p", json.dumps([{"node_ids": ["a", "b"]}]), "pending", "now"),
        )
    db.commit()
    db.close()
    monkeypatch.setattr(app_module, "get_graph_data", lambda project_id: graph)

    with pytest.raises(app_module.GraphValidationError, match="原始审核建议"):
        app_module.confirm_project_graph_merge("p", "tamper", [{"node_ids": ["a", "x"]}])
    with pytest.raises(app_module.GraphValidationError, match="跨实体类型"):
        app_module.confirm_project_graph_merge("p", "cross", [{"node_ids": ["a", "b"]}])


def test_load_llm_merge_groups_rejects_invalid_json(app_module):
    graph = {"nodes": [], "edges": []}

    with pytest.raises(app_module.JsonParseError, match="AI 节点融合返回内容不是合法 JSON"):
        app_module.load_llm_merge_groups("not json", graph)


def test_llm_merge_groups_reject_explicit_non_merge_suggestions(app_module):
    graph = {
        "nodes": [
            {"id": "error", "label": "Feature", "name": "重构误差"},
            {"id": "video", "label": "Feature", "name": "视频特征"},
            {"id": "window", "label": "Feature", "name": "时间窗口平滑"},
        ],
        "edges": [],
    }
    content = json.dumps({
        "groups": [{
            "node_ids": ["error", "video", "window"],
            "reason": "这些节点都是 Feature 类型，但名称不同，没有明确同义关系，因此不合并。",
        }]
    }, ensure_ascii=False)

    groups, skipped = app_module.load_llm_merge_groups(content, graph)

    assert groups == []
    assert skipped[0]["reason"] == "LLM 理由明确表示这些节点不应合并"


def test_llm_merge_group_with_null_reason_is_still_reviewable(app_module):
    graph = {
        "nodes": [
            {"id": "porosity", "label": "WeldingDefect", "name": "气孔"},
            {"id": "weld_porosity", "label": "WeldingDefect", "name": "Weld porosity"},
        ],
        "edges": [],
    }
    content = json.dumps({
        "groups": [{"node_ids": ["porosity", "weld_porosity"], "reason": None}]
    })

    groups, skipped = app_module.load_llm_merge_groups(content, graph)

    assert skipped == []
    assert groups == [{
        "node_ids": ["porosity", "weld_porosity"],
        "reason": "",
    }]


def test_extract_entities_with_llm_chunks_long_text(app_module, monkeypatch):
    calls = []

    def fake_request(client, model, text, schema_def=None, repair_instruction=None):
        calls.append(text)
        chunk_no = text.split("[文档分块 ", 1)[1].split("/", 1)[0]
        node_id = f"feature_chunk_{chunk_no}"
        return (
            '{"nodes": ['
            f'{{"id": "{node_id}", "label": "Feature", "name": "分块特征{chunk_no}", "properties": {{}}}}'
            '], "edges": []}'
        )

    monkeypatch.setenv("LLM_CHUNK_CHARS", "1000")
    monkeypatch.setenv("LLM_CHUNK_OVERLAP_CHARS", "0")
    monkeypatch.setenv("LLM_MAX_CHUNKS", "10")
    monkeypatch.setenv("LLM_CHUNK_CONCURRENCY", "2")
    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", fake_request)

    result = app_module.extract_entities_with_llm("焊" * 2500)

    assert len(calls) == 3
    assert [node["name"] for node in result["nodes"]] == ["分块特征1", "分块特征2", "分块特征3"]
    for node in result["nodes"]:
        assert node["id"].startswith("node_")
        uuid.UUID(node["id"].removeprefix("node_"))


def test_chunk_requests_respect_shared_concurrency_limit(app_module, monkeypatch):
    lock = threading.Lock()
    active = 0
    max_active = 0

    def fake_request(client, model, text, schema_def=None, repair_instruction=None):
        nonlocal active, max_active
        chunk_no = text.split("[文档分块 ", 1)[1].split("/", 1)[0]
        with lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return json.dumps({
            "nodes": [{
                "id": f"feature_{chunk_no}", "label": "Feature",
                "name": f"特征{chunk_no}", "properties": {},
            }],
            "edges": [],
        }, ensure_ascii=False)

    monkeypatch.setenv("LLM_CHUNK_CHARS", "1000")
    monkeypatch.setenv("LLM_CHUNK_OVERLAP_CHARS", "0")
    monkeypatch.setenv("LLM_CHUNK_CONCURRENCY", "2")
    monkeypatch.setattr(app_module, "get_llm_config", lambda overrides=None: ("key", "url", "model"))
    monkeypatch.setattr(app_module, "get_openai_client", lambda llm_config=None: object())
    monkeypatch.setattr(app_module, "request_graph_extraction", fake_request)

    app_module.extract_entities_with_llm("焊" * 4000)

    assert max_active == 2
