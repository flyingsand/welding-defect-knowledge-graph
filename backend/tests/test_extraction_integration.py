import os
import pytest


def assert_valid_graph(graph_data):
    assert graph_data["nodes"]
    for node in graph_data["nodes"]:
        assert node["id"]
        assert node["label"]
        assert node["name"]
        assert isinstance(node["properties"], dict)

    node_ids = {node["id"] for node in graph_data["nodes"]}
    for edge in graph_data["edges"]:
        assert edge["source"] in node_ids
        assert edge["target"] in node_ids
        assert edge["type"]
        assert isinstance(edge["properties"], dict)


@pytest.mark.integration
def test_real_llm_extraction_returns_valid_graph_for_short_text(app_module):
    text = (
        "焊接样本 S001 出现气孔缺陷。图像中可见圆形黑色孔洞，"
        "电压波形在 200ms 采样窗口内存在短时波动。视觉检测和电压信号分析可用于识别该缺陷。"
    )
    raw_response = None
    api_key, base_url, model = app_module.get_llm_config()
    client = app_module.get_openai_client()

    try:
        raw_response = app_module.request_graph_extraction(client, model, text)
        graph_data = app_module.load_graph_json(raw_response)
    except Exception as exc:
        preview = (raw_response or "")[:1000]
        pytest.fail(
            "真实模型抽取失败："
            f"model={model}, base_url={base_url}, input_chars={len(text)}, "
            f"api_key_present={bool(api_key)}, error={exc}, raw_response_preview={preview}"
        )

    assert_valid_graph(graph_data)


@pytest.mark.integration
def test_real_llm_extraction_returns_valid_graph_for_long_article(app_module):
    paragraph = (
        "焊接样本在视觉图像中出现圆形气孔，同时电压与声音信号呈现短时波动。"
        "系统使用图像纹理、频谱能量和电流统计特征进行多模态检测，"
        "并将气体保护不足记录为可能的工艺因素。"
    )
    text = "\n".join(f"段落 {index}：{paragraph}" for index in range(1, 121))
    api_key, base_url, model = app_module.get_llm_config()

    assert len(text) > 10000

    try:
        graph_data = app_module.extract_entities_with_llm(text)
    except Exception as exc:
        pytest.fail(
            "真实长文本模型抽取失败："
            f"model={model}, base_url={base_url}, input_chars={len(text)}, "
            f"api_key_present={bool(api_key)}, error={exc}"
        )

    assert_valid_graph(graph_data)


def test_integration_tests_are_opt_in():
    assert os.getenv("RUN_LLM_INTEGRATION_TESTS") in (None, "0", "1")
