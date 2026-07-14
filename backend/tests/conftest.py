import json
import os
import sys
from pathlib import Path

import pytest


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("KG_SKIP_BOOTSTRAP", "1")


@pytest.fixture
def app_module():
    import app

    return app


@pytest.fixture
def sample_graph():
    return {
        "nodes": [
            {
                "id": "defect_porosity",
                "label": "WeldingDefect",
                "name": "气孔",
                "properties": {"description": "熔池气体未及时逸出形成孔洞"},
            },
            {
                "id": "method_visual_detection",
                "label": "DetectionMethod",
                "name": "视觉检测",
                "properties": {},
            },
        ],
        "edges": [
            {
                "source": "method_visual_detection",
                "target": "defect_porosity",
                "type": "CAN_DETECT",
                "properties": {},
            }
        ],
    }


@pytest.fixture
def sample_graph_json(sample_graph):
    return json.dumps(sample_graph, ensure_ascii=False)


def pytest_collection_modifyitems(config, items):
    run_integration = os.getenv("RUN_LLM_INTEGRATION_TESTS") == "1"
    has_api_key = bool(os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY"))
    if run_integration and has_api_key:
        return

    reason = "set RUN_LLM_INTEGRATION_TESTS=1 and configure DEEPSEEK_API_KEY or OPENAI_API_KEY"
    skip_integration = pytest.mark.skip(reason=reason)
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip_integration)
