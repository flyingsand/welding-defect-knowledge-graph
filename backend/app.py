"""
Knowledge Graph Application - Backend
Flask + Neo4j + SQLite + LLM (OpenAI-compatible)
"""

import os
import json
import importlib.util
import re
import tempfile
import uuid
import sqlite3
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from neo4j import GraphDatabase
from openai import OpenAI
from welding_demo import (
    DEMO_PROJECT_ID,
    DEMO_PROJECT_NAME,
    WELDING_DEMO_GRAPH,
    WELDING_MERGE_DEMO_GRAPH,
    WELDING_SCHEMA_DEF,
)
from checker_runtime import (
    checker_catalog, project_runtime, runtime, signal_catalog, signal_catalog_details,
)
from interactive_demo import (
    INTERACTIVE_DEMO_GRAPH,
    INTERACTIVE_DEMO_PROJECT_ID,
    INTERACTIVE_DEMO_PROJECT_NAME,
    INTERACTIVE_SAMPLES,
)
from diagnosis_engine import diagnose_from_graph
from diagnosis_runtime import (
    CATEGORY_ALIASES,
    DIAGNOSABLE_CATEGORIES,
    DiagnosisInputError,
    DiagnosisPolicy,
    DiagnosisSessionRegistry,
    normalize_classification,
)
from model_inference import (
    DETECTION_METHODS,
    ModelInferenceError,
    model_adapter_status,
    run_model_inference,
    select_detection_method,
)
from continuous_data import ContinuousDataError, continuous_records

# ── Config ──────────────────────────────────────────────
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASS", "knowledge2024")
UPLOAD_DIR = os.getenv("UPLOAD_DIR", os.path.join(os.path.dirname(__file__), "uploads"))
DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(__file__), "knowledge.db"))
SIGNAL_SOURCE_ROOT = os.getenv(
    "SIGNAL_SOURCE_ROOT", os.path.join(os.path.dirname(__file__), "signal_sources")
)
DIAGNOSIS_CONSECUTIVE_IMAGES = int(os.getenv("DIAGNOSIS_CONSECUTIVE_IMAGES", "5"))
DIAGNOSIS_RECOVERY_IMAGES = int(os.getenv("DIAGNOSIS_RECOVERY_IMAGES", "3"))
DIAGNOSIS_MINIMUM_CLASS_SCORE = float(os.getenv("DIAGNOSIS_MINIMUM_CLASS_SCORE", "0"))

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
os.makedirs(SIGNAL_SOURCE_ROOT, exist_ok=True)

app = Flask(__name__)
CORS(app)

diagnosis_sessions = DiagnosisSessionRegistry(DiagnosisPolicy(
    consecutive_anomaly_images=DIAGNOSIS_CONSECUTIVE_IMAGES,
    recovery_normal_images=DIAGNOSIS_RECOVERY_IMAGES,
    minimum_class_score=DIAGNOSIS_MINIMUM_CLASS_SCORE,
))

# ── Neo4j Driver ────────────────────────────────────────
driver = None


def get_neo4j_driver():
    """Create the Neo4j driver lazily so unit tests can import this module safely."""
    global driver
    if driver is None:
        driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))
    return driver


def run_cypher(query, params=None):
    """Execute a Cypher query and return records."""
    with get_neo4j_driver().session() as session:
        result = session.run(query, params or {})
        return [record.data() for record in result]


def sanitize_graph_identifier(value, field_name):
    """Return a safe Neo4j label/type identifier or reject an empty value."""
    value = str(value or "").strip().replace(" ", "_")
    sanitized = "".join(char for char in value if char.isalnum() or char == "_")
    if not sanitized:
        raise GraphValidationError("invalid_identifier", f"{field_name} 不能为空")
    return sanitized


def validate_editable_properties(properties, protected_keys):
    """Validate user-editable Neo4j properties and protect system metadata."""
    if properties is None:
        return {}
    if not isinstance(properties, dict):
        raise GraphValidationError("invalid_properties", "properties 必须是对象")
    forbidden = sorted(set(properties) & set(protected_keys))
    if forbidden:
        raise GraphValidationError(
            "protected_properties", f"不能修改系统属性：{', '.join(forbidden)}"
        )
    for key, value in properties.items():
        if not str(key).strip():
            raise GraphValidationError("invalid_property_key", "属性名不能为空")
        scalar = value is None or isinstance(value, (str, int, float, bool))
        scalar_list = isinstance(value, list) and all(
            item is None or isinstance(item, (str, int, float, bool)) for item in value
        )
        if not scalar and not scalar_list:
            raise GraphValidationError("invalid_property_value", f"属性 {key} 不支持嵌套对象")
    return dict(properties)


# ── SQLite Setup ────────────────────────────────────────
def default_signal_code_path(project_id):
    safe_project_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(project_id))
    return f"projects/{safe_project_id}/checkers.py"


def ensure_default_signal_script(project_id):
    """Create the per-project Checker module used when no custom path is configured."""
    relative_path = default_signal_code_path(project_id)
    target = Path(SIGNAL_SOURCE_ROOT) / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_text(
            '"""Project Checker adapters managed by the knowledge graph application."""\n',
            encoding="utf-8",
        )
    return relative_path


def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            schema_def TEXT,
            created_at TEXT,
            updated_at TEXT
        )
    """)
    project_columns = {row[1] for row in c.execute("PRAGMA table_info(projects)").fetchall()}
    if "signal_code_path" not in project_columns:
        c.execute("ALTER TABLE projects ADD COLUMN signal_code_path TEXT DEFAULT ''")
    for project_id, signal_code_path in c.execute(
        "SELECT id, signal_code_path FROM projects"
    ).fetchall():
        if not str(signal_code_path or "").strip():
            default_path = ensure_default_signal_script(project_id)
            c.execute(
                "UPDATE projects SET signal_code_path=? WHERE id=?",
                (default_path, project_id),
            )
    c.execute("""
        CREATE TABLE IF NOT EXISTS upload_history (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            filename TEXT,
            file_type TEXT,
            node_count INTEGER DEFAULT 0,
            edge_count INTEGER DEFAULT 0,
            status TEXT DEFAULT 'pending',
            created_at TEXT,
            FOREIGN KEY (project_id) REFERENCES projects(id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS merge_reviews (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            groups_json TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            created_at TEXT,
            confirmed_at TEXT,
            FOREIGN KEY (project_id) REFERENCES projects(id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS checker_todos (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            upload_id TEXT,
            node_id TEXT NOT NULL,
            checker_key TEXT NOT NULL,
            name TEXT NOT NULL,
            input_field TEXT NOT NULL,
            input_type TEXT NOT NULL,
            outputs_json TEXT NOT NULL,
            implementation_spec TEXT NOT NULL,
            adapter_code_path TEXT,
            adapter_preview TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(upload_id, node_id),
            FOREIGN KEY (project_id) REFERENCES projects(id)
        )
    """)
    conn.commit()
    conn.close()


def resolve_signal_code_path(relative_path, *, require_file=True):
    """Resolve a project signal script without allowing escape from the configured root."""
    value = str(relative_path or "").strip()
    if not value:
        raise GraphValidationError("missing_signal_code_path", "请先配置项目的信号 Python 脚本地址")
    candidate = Path(value)
    if candidate.is_absolute() or candidate.suffix.lower() != ".py":
        raise GraphValidationError(
            "invalid_signal_code_path", "信号代码地址必须是 SIGNAL_SOURCE_ROOT 下的相对 .py 路径"
        )
    root = Path(SIGNAL_SOURCE_ROOT).resolve()
    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise GraphValidationError("invalid_signal_code_path", "信号代码地址不能超出配置根目录") from exc
    if require_file and (not resolved.is_file()):
        raise GraphValidationError("signal_code_not_found", f"信号 Python 脚本不存在：{value}")
    return resolved


def normalize_signal_code_path(relative_path, *, require_file=True):
    if not str(relative_path or "").strip():
        return ""
    resolved = resolve_signal_code_path(relative_path, require_file=require_file)
    return resolved.relative_to(Path(SIGNAL_SOURCE_ROOT).resolve()).as_posix()


def project_signal_path_or_default(project_id, requested_path):
    value = str(requested_path or "").strip()
    if not value:
        return ensure_default_signal_script(project_id)
    return normalize_signal_code_path(value, require_file=True)


def list_signal_source_files():
    """List selectable Python files without exposing paths outside SIGNAL_SOURCE_ROOT."""
    root = Path(SIGNAL_SOURCE_ROOT).resolve()
    root.mkdir(parents=True, exist_ok=True)
    files = []
    for candidate in root.rglob("*.py"):
        try:
            resolved = candidate.resolve()
            relative = resolved.relative_to(root)
        except (OSError, ValueError):
            continue
        if resolved.is_file() and "__pycache__" not in relative.parts:
            files.append(relative.as_posix())
    return sorted(set(files))


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_demo_project():
    """Create or refresh the built-in welding demo project metadata."""
    now = datetime.utcnow().isoformat()
    signal_code_path = ensure_default_signal_script(DEMO_PROJECT_ID)
    db = get_db()
    row = db.execute("SELECT id FROM projects WHERE id=?", (DEMO_PROJECT_ID,)).fetchone()
    if row:
        db.execute(
            "UPDATE projects SET name=?, description=?, schema_def=?, "
            "signal_code_path=COALESCE(NULLIF(signal_code_path, ''), ?), updated_at=? WHERE id=?",
            (
                DEMO_PROJECT_NAME,
                "内置离线示例：焊接缺陷、样本、图片、200ms 电压/电流/声音波形、工艺因素和检测方法。",
                WELDING_SCHEMA_DEF,
                signal_code_path,
                now,
                DEMO_PROJECT_ID,
            ),
        )
    else:
        db.execute(
            "INSERT INTO projects "
            "(id, name, description, schema_def, signal_code_path, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                DEMO_PROJECT_ID,
                DEMO_PROJECT_NAME,
                "内置离线示例：焊接缺陷、样本、图片、200ms 电压/电流/声音波形、工艺因素和检测方法。",
                WELDING_SCHEMA_DEF,
                signal_code_path,
                now,
                now,
            ),
        )
    db.commit()
    db.close()
    return DEMO_PROJECT_ID


def ensure_interactive_demo_project():
    now = datetime.utcnow().isoformat()
    signal_code_path = ensure_default_signal_script(INTERACTIVE_DEMO_PROJECT_ID)
    db = get_db()
    description = "检查器输出多类型异常信号，节点按属性过滤、传播并聚合告警。"
    row = db.execute("SELECT id FROM projects WHERE id=?", (INTERACTIVE_DEMO_PROJECT_ID,)).fetchone()
    if row:
        db.execute(
            "UPDATE projects SET name=?, description=?, "
            "signal_code_path=COALESCE(NULLIF(signal_code_path, ''), ?), updated_at=? WHERE id=?",
            (INTERACTIVE_DEMO_PROJECT_NAME, description, signal_code_path, now,
             INTERACTIVE_DEMO_PROJECT_ID),
        )
    else:
        db.execute(
            "INSERT INTO projects "
            "(id, name, description, schema_def, signal_code_path, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (INTERACTIVE_DEMO_PROJECT_ID, INTERACTIVE_DEMO_PROJECT_NAME, description, "",
             signal_code_path, now, now),
        )
    db.commit()
    db.close()
    return INTERACTIVE_DEMO_PROJECT_ID


if os.getenv("KG_SKIP_BOOTSTRAP") != "1":
    init_db()
    ensure_demo_project()


# ── File Parsers ────────────────────────────────────────
def parse_txt(filepath):
    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def parse_csv(filepath):
    import csv
    rows = []
    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        reader = csv.reader(f)
        for row in reader:
            rows.append(row)
    if not rows:
        return ""
    header = rows[0]
    lines = [",".join(header)]
    for row in rows[1:]:
        lines.append(",".join(row))
    return "\n".join(lines)


def parse_json_file(filepath):
    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        data = json.load(f)
    return json.dumps(data, ensure_ascii=False, indent=2)


def parse_docx(filepath):
    from docx import Document
    doc = Document(filepath)
    return "\n".join([p.text for p in doc.paragraphs if p.text.strip()])


def parse_pdf(filepath):
    from PyPDF2 import PdfReader
    reader = PdfReader(filepath)
    texts = []
    for page in reader.pages:
        t = page.extract_text()
        if t:
            texts.append(t)
    return "\n".join(texts)


def parse_xlsx(filepath):
    from openpyxl import load_workbook
    wb = load_workbook(filepath, read_only=True)
    lines = []
    for sheet in wb.sheetnames:
        ws = wb[sheet]
        for row in ws.iter_rows(values_only=True):
            line = ",".join([str(c) if c is not None else "" for c in row])
            lines.append(line)
    return "\n".join(lines)


def parse_md(filepath):
    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


PARSERS = {
    ".txt": parse_txt,
    ".csv": parse_csv,
    ".json": parse_json_file,
    ".docx": parse_docx,
    ".pdf": parse_pdf,
    ".xlsx": parse_xlsx,
    ".xls": parse_xlsx,
    ".md": parse_md,
    ".markdown": parse_md,
}


def parse_file(filepath):
    ext = os.path.splitext(filepath)[1].lower()
    parser = PARSERS.get(ext)
    if parser:
        return parser(filepath)
    # fallback: try as text
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception:
        return ""


# ── LLM Entity Extraction ──────────────────────────────
def get_llm_config(overrides=None):
    """Read DeepSeek/OpenAI-compatible configuration when AI extraction is used."""
    overrides = overrides or {}
    api_key = (
        overrides.get("api_key")
        or os.getenv("DEEPSEEK_API_KEY")
        or os.getenv("OPENAI_API_KEY")
    )
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY 未配置。离线 demo 可正常使用；如需 AI 抽取，请先设置 API Key。")

    base_url = (
        overrides.get("base_url")
        or os.getenv("DEEPSEEK_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or "https://api.deepseek.com"
    )
    model = (
        overrides.get("model")
        or os.getenv("DEEPSEEK_MODEL")
        or os.getenv("OPENAI_MODEL")
        or "deepseek-v4-flash"
    )
    return api_key, base_url, model


def get_openai_client(llm_config=None):
    """Create an OpenAI-compatible client for DeepSeek or legacy providers."""
    api_key, base_url, _ = get_llm_config(llm_config)
    return OpenAI(api_key=api_key, base_url=base_url)


def structured_llm_request_options(model):
    """Return provider-specific options for fast deterministic JSON generation."""
    if model in {"deepseek-v4-flash", "deepseek-v4-pro"}:
        return {"extra_body": {"thinking": {"type": "disabled"}}}
    return {}


class GraphValidationError(ValueError):
    """Validation error with a machine-readable code for extraction recovery."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class JsonParseError(ValueError):
    """JSON parsing error with original content for repair attempts."""

    def __init__(self, message, content):
        super().__init__(message)
        self.content = content


class LLMTruncatedError(ValueError):
    """Raised when the provider stops because max_tokens was exhausted."""

    def __init__(self, message, partial_content=""):
        super().__init__(message)
        self.partial_content = partial_content or ""


def normalize_graph_data(
    data, drop_invalid_edges=False, validate_signal_filters=False,
    validate_checker_candidates=False, external_node_ids=None, external_checker_keys=None,
):
    """Validate the LLM response before inserting it into Neo4j."""
    if not isinstance(data, dict):
        raise GraphValidationError("not_object", "AI 返回内容不是 JSON 对象")

    nodes = data.get("nodes")
    edges = data.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise GraphValidationError("missing_arrays", "AI 返回 JSON 缺少 nodes 或 edges 数组")

    external_node_ids = set(external_node_ids or [])
    signal_diagnostics = []
    filtered_nodes = []
    for idx, node in enumerate(nodes, start=1):
        if not isinstance(node, dict):
            raise GraphValidationError("invalid_node", f"第 {idx} 个节点不是 JSON 对象")
        if not node.get("id") or not node.get("label"):
            raise GraphValidationError("invalid_node", f"第 {idx} 个节点缺少 id 或 label")
        node.setdefault("name", node["id"])
        if not isinstance(node.get("properties", {}), dict):
            raise GraphValidationError("invalid_properties", f"节点 {node['id']} 的 properties 必须是 JSON 对象")
        node.setdefault("properties", {})
        if node["id"] in external_node_ids:
            signal_diagnostics.append({
                "node_id": node["id"], "code": "protected_checker_redeclared",
                "message": "AI 重复输出了已存在的受保护检查器；已忽略该节点副本并保留真实节点引用",
            })
            continue
        filtered_nodes.append(node)
    nodes = filtered_nodes

    if validate_signal_filters or validate_checker_candidates:
        validate_ai_checker_nodes(nodes, external_checker_keys)
    if validate_signal_filters:
        signal_diagnostics.extend(validate_ai_signal_selections(nodes))

    node_ids = {node["id"] for node in nodes}
    valid_endpoint_ids = node_ids | external_node_ids
    valid_edges = []
    for idx, edge in enumerate(edges, start=1):
        if not isinstance(edge, dict):
            raise GraphValidationError("invalid_edge", f"第 {idx} 条关系不是 JSON 对象")
        if not edge.get("source") or not edge.get("target") or not edge.get("type"):
            raise GraphValidationError("invalid_edge", f"第 {idx} 条关系缺少 source、target 或 type")
        if edge["source"] not in valid_endpoint_ids or edge["target"] not in valid_endpoint_ids:
            if drop_invalid_edges:
                continue
            raise GraphValidationError("missing_edge_node", f"第 {idx} 条关系引用了不存在的节点")
        if not isinstance(edge.get("properties", {}), dict):
            raise GraphValidationError("invalid_properties", f"关系 {edge['type']} 的 properties 必须是 JSON 对象")
        edge.setdefault("properties", {})
        valid_edges.append(edge)

    result = {"nodes": nodes, "edges": valid_edges if drop_invalid_edges else edges}
    if validate_signal_filters or validate_checker_candidates:
        validate_ai_checker_relationships(nodes, result["edges"])
    if validate_signal_filters:
        validate_ai_executable_method_relationships(nodes, result["edges"])
    if signal_diagnostics:
        result["signal_diagnostics"] = signal_diagnostics
        suggestions = [item["suggestion"] for item in signal_diagnostics if item.get("suggestion")]
        if suggestions:
            result["signal_suggestions"] = suggestions
    return result


SIGNAL_SEMANTIC_TERMS = {
    "voltage.low": ("低电压", "电压过低", "欠压", "电弧过短"),
    "voltage.high": ("高电压", "电压过高", "过压", "热输入过大", "烧穿"),
    "current.drop": ("电流跌落", "电流下降", "电流骤降", "供电波动"),
    "sound.energy_spike": ("声音能量", "声能", "声学异常", "声音突增", "飞溅"),
    "image.porosity": ("图像气孔", "视觉气孔", "气孔图像", "孔洞外观"),
}

def infer_accepted_signals(node):
    """Conservatively map an AI-created node's explicit semantics to stable keys."""
    if node.get("label") not in {"ProcessFactor", "Feature", "Anomaly", "WeldingDefect", "Entity"}:
        return []
    properties = node.get("properties") or {}
    text = " ".join(str(value) for value in (
        node.get("name", ""), properties.get("description", ""), properties.get("business_meaning", "")
    )).lower()
    matches = [key for key, terms in SIGNAL_SEMANTIC_TERMS.items() if any(term.lower() in text for term in terms)]
    return matches


def validate_ai_signal_selections(nodes, infer_missing=True):
    """Validate each AI node independently so one bad filter never drops a batch."""
    known = set(signal_catalog())
    # A Checker created in the same AI batch is not registered until the backend
    # restarts, but its declared outputs are valid review-time signal sources.
    for candidate in nodes:
        if candidate.get("label") != "Checker":
            continue
        outputs = (candidate.get("properties") or {}).get("outputs")
        if isinstance(outputs, list):
            known.update(key for key in outputs if isinstance(key, str))

    diagnostics = []
    for node in nodes:
        properties = node.get("properties") or {}
        node["properties"] = properties
        node_id = node.get("id", "")
        if "accepted_signals" not in properties:
            if not infer_missing:
                continue
            inferred = infer_accepted_signals(node)
            if inferred:
                properties["accepted_signals"] = inferred
                properties["accepted_signals_reason"] = "根据节点名称/描述中的明确业务语义与信号目录精确匹配"
            if "accepted_signals" not in properties:
                # Missing accepted_signals is the documented "receive all"
                # default, not an uncertainty that requires user action.
                continue
        accepted = properties.get("accepted_signals")
        if not isinstance(accepted, list) or any(not isinstance(key, str) for key in accepted):
            properties.pop("accepted_signals", None)
            properties["accepted_signals_uncertainty"] = "AI 返回的 accepted_signals 不是字符串数组，已拒绝并改为未配置，请审核"
            diagnostics.append({"node_id": node_id, "code": "invalid_accepted_signals",
                                "message": "accepted_signals 必须是已知信号键字符串数组"})
            continue
        accepted = list(dict.fromkeys(key.strip() for key in accepted))
        unknown = [key for key in accepted if key not in known]
        valid = [key for key in accepted if key in known]
        if unknown:
            properties["accepted_signals"] = valid + unknown
            properties["accepted_signals_pending_checker"] = unknown
            properties["accepted_signals_uncertainty"] = (
                f"以下信号尚无 Checker 发射，已保留为待补全建议：{', '.join(unknown)}"
            )
            for key in unknown:
                diagnostics.append({
                    "node_id": node_id, "code": "missing_checker_signal", "unknown_keys": [key],
                    "message": f"建议补充可发射 {key} 的 Checker；当前关系可安全保留但不会被该信号激活",
                    "suggestion": {
                        "node_id": node_id,
                        "node_name": node.get("name", node_id),
                        "signal_key": key,
                        "checker_key": f"{key.replace('.', '_')}_checker",
                        "status": "pending_checker",
                    },
                })
        else:
            properties["accepted_signals"] = valid
            properties.pop("accepted_signals_pending_checker", None)
        node["properties"] = properties
    return diagnostics


CHECKER_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]*$")
ADAPTER_INPUT_TYPES = {"string", "float", "int", "bool", "json"}


def validate_ai_executable_method_relationships(nodes, edges):
    """Reject legacy method-to-feature modeling when no real Checker can back it."""
    node_by_id = {node["id"]: node for node in nodes}
    known_signals = set(signal_catalog())
    for edge in edges:
        if edge.get("type") not in {"CAN_DETECT", "HAS_FEATURE"}:
            continue
        source = node_by_id.get(edge.get("source"))
        target = node_by_id.get(edge.get("target"))
        if (
            not source
            or not target
            or source.get("label") != "DetectionMethod"
            or target.get("label") != "Feature"
        ):
            continue
        accepted = (target.get("properties") or {}).get("accepted_signals")
        if isinstance(accepted, list) and known_signals.intersection(accepted):
            # A later deterministic pass can reuse the project's real Checker.
            continue
        raise GraphValidationError(
            "executable_method_requires_checker",
            f"具体检测方法“{source.get('name', source['id'])}”正在产生 Feature "
            f"“{target.get('name', target['id'])}”，必须改为带 checker_key、input_field、"
            "input_type、outputs、implementation_spec 的 Checker，并使用 "
            "DataType -[FEEDS_CHECKER]-> Checker -[SIGNALS_TO]-> Feature",
        )


def validate_ai_checker_nodes(nodes, external_checker_keys=None):
    """Validate structured AI Checker metadata without accepting executable source."""
    seen = set()
    registered_catalog = {item["key"]: item for item in checker_catalog()}
    external_checker_keys = set(external_checker_keys or [])
    for node in nodes:
        if node.get("label") != "Checker":
            continue
        properties = node.get("properties") or {}
        checker_key = str(properties.get("checker_key") or "").strip()
        input_field = str(properties.get("input_field") or "").strip()
        outputs = properties.get("outputs")
        implementation_spec = str(properties.get("implementation_spec") or "").strip()
        input_type = str(properties.get("input_type") or "json").strip().lower()
        if not CHECKER_KEY_PATTERN.fullmatch(checker_key):
            raise GraphValidationError(
                "invalid_checker_key", f"Checker {node.get('id')} 的 checker_key 格式无效"
            )
        if checker_key in external_checker_keys:
            raise GraphValidationError(
                "registered_checker_redeclared", f"Checker 已注册，AI 不得重复创建：{checker_key}"
            )
        if checker_key in registered_catalog:
            registered = registered_catalog[checker_key]
            outputs = list(registered["outputs"])
            implementation_spec = implementation_spec or registered.get("description") or (
                f"调用已注册 Checker {checker_key}"
            )
            properties["registered_checker_reference"] = True
        if checker_key in seen:
            raise GraphValidationError("duplicate_checker_key", f"Checker key 重复：{checker_key}")
        seen.add(checker_key)
        if not input_field:
            raise GraphValidationError(
                "missing_checker_input_field", f"Checker {checker_key} 缺少 input_field"
            )
        if (
            not isinstance(outputs, list)
            or not outputs
            or any(not isinstance(key, str) or not CHECKER_KEY_PATTERN.fullmatch(key.strip()) for key in outputs)
        ):
            raise GraphValidationError(
                "invalid_checker_outputs", f"Checker {checker_key} 的 outputs 必须是稳定信号 key 数组"
            )
        if not implementation_spec:
            raise GraphValidationError(
                "missing_implementation_spec", f"Checker {checker_key} 缺少 implementation_spec"
            )
        if input_type not in ADAPTER_INPUT_TYPES:
            raise GraphValidationError(
                "invalid_checker_input_type",
                f"Checker {checker_key} 的 input_type 必须是 {', '.join(sorted(ADAPTER_INPUT_TYPES))} 之一",
            )
        properties["checker_key"] = checker_key
        properties["input_field"] = input_field
        properties["outputs"] = list(dict.fromkeys(key.strip() for key in outputs))
        properties["implementation_spec"] = implementation_spec
        properties["input_type"] = input_type
        node["properties"] = properties


def validate_ai_checker_relationships(nodes, edges):
    checker_ids = {node["id"] for node in nodes if node.get("label") == "Checker"}
    node_by_id = {node["id"]: node for node in nodes}
    for checker_id in checker_ids:
        has_input = any(
            edge.get("target") == checker_id and edge.get("type") == "FEEDS_CHECKER"
            for edge in edges
        )
        has_output = any(
            edge.get("source") == checker_id and edge.get("type") == "SIGNALS_TO"
            for edge in edges
        )
        if not has_input or not has_output:
            raise GraphValidationError(
                "invalid_checker_routing",
                f"Checker {checker_id} 必须同时具有入向 FEEDS_CHECKER 和出向 SIGNALS_TO 关系",
            )
        outgoing_targets = [
            node_by_id.get(edge.get("target"))
            for edge in edges
            if edge.get("source") == checker_id and edge.get("type") == "SIGNALS_TO"
        ]
        known_targets = [target for target in outgoing_targets if target]
        direct_output = bool(
            (node_by_id[checker_id].get("properties") or {}).get("direct_defect_output")
        )
        if (
            known_targets
            and all(target.get("label") == "WeldingDefect" for target in known_targets)
            and not direct_output
        ):
            raise GraphValidationError(
                "checker_requires_intermediate_node",
                f"Checker {checker_id} 不能只直连 WeldingDefect；"
                "请先连接 ProcessFactor、Feature 或 Anomaly。"
            )


def project_signal_code_path(project_id):
    db = get_db()
    row = db.execute("SELECT signal_code_path FROM projects WHERE id=?", (project_id,)).fetchone()
    db.close()
    return str(row["signal_code_path"] or "") if row else ""


def build_adapter_source(project_id, node):
    """Generate a deterministic, reviewable Checker scaffold from structured metadata."""
    properties = node.get("properties") or {}
    checker_key = properties["checker_key"]
    outputs = properties["outputs"]
    implementation_spec = properties["implementation_spec"]
    input_type = properties.get("input_type", "json")
    function_name = "kg_adapter_" + re.sub(r"[^a-zA-Z0-9_]", "_", checker_key)
    converter = {
        "string": "str(value)",
        "float": "float(value)",
        "int": "int(value)",
        "bool": "value if isinstance(value, bool) else str(value).strip().lower() in {'1', 'true', 'yes', 'on'}",
        "json": "value",
    }[input_type]
    metadata = {
        key: {
            "description_zh": f"{node.get('name', checker_key)}输出信号：{key}",
            "business_meaning": implementation_spec,
            "typical_trigger": "待开发者按 implementation_spec 实现",
            "severity_meaning": "实现后应返回 0~1，数值越大表示异常越严重",
        }
        for key in outputs
    }
    marker_id = f"{project_id}:{checker_key}"
    return (
        f"# >>> KG_ADAPTER:{marker_id}\n"
        "from checker_runtime import checker\n\n"
        f"@checker({checker_key!r}, outputs={outputs!r}, description={implementation_spec!r}, "
        f"signal_metadata={metadata!r})\n"
        f"def {function_name}(value, context):\n"
        f"    value = {converter}\n"
        f"    raise NotImplementedError({('待实现 Checker：' + implementation_spec)!r})\n"
        f"# <<< KG_ADAPTER:{marker_id}\n"
    )


def add_adapter_previews(project_id, graph):
    code_path = project_signal_code_path(project_id)
    for node in graph.get("nodes", []):
        if node.get("label") != "Checker":
            continue
        if (node.get("properties") or {}).get("registered_checker_reference"):
            continue
        node["adapter_preview"] = build_adapter_source(project_id, node)
        node["adapter_code_path"] = code_path
    return graph


def save_checker_todos(project_id, upload_id, graph):
    """Persist AI Checker candidates independently from the review dialog."""
    now = datetime.utcnow().isoformat()
    db = get_db()
    saved = 0
    for node in graph.get("nodes", []):
        if node.get("label") != "Checker":
            continue
        properties = node.get("properties") or {}
        if properties.get("registered_checker_reference"):
            continue
        db.execute(
            "INSERT OR REPLACE INTO checker_todos "
            "(id, project_id, upload_id, node_id, checker_key, name, input_field, input_type, "
            "outputs_json, implementation_spec, adapter_code_path, adapter_preview, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                str(uuid.uuid4()), project_id, upload_id, node["id"],
                properties["checker_key"], node.get("name", properties["checker_key"]),
                properties["input_field"], properties.get("input_type", "json"),
                json.dumps(properties["outputs"], ensure_ascii=False),
                properties["implementation_spec"], node.get("adapter_code_path", ""),
                node.get("adapter_preview", ""), now,
            ),
        )
        saved += 1
    db.commit()
    db.close()
    return saved


def list_checker_todos(project_id):
    db = get_db()
    rows = db.execute(
        "SELECT * FROM checker_todos WHERE project_id=? ORDER BY created_at DESC",
        (project_id,),
    ).fetchall()
    db.close()
    todos = []
    for row in rows:
        item = dict(row)
        item["outputs"] = json.loads(item.pop("outputs_json"))
        todos.append(item)
    return todos


def delete_checker_todo(project_id, todo_id):
    db = get_db()
    cursor = db.execute(
        "DELETE FROM checker_todos WHERE id=? AND project_id=?",
        (todo_id, project_id),
    )
    db.commit()
    deleted = cursor.rowcount
    db.close()
    if not deleted:
        raise LookupError("Checker TODO 不存在")


def delete_confirmed_checker_todos(project_id, upload_id, graph):
    node_ids = [
        node["id"] for node in graph.get("nodes", []) if node.get("label") == "Checker"
    ]
    if not node_ids:
        return
    placeholders = ",".join("?" for _ in node_ids)
    db = get_db()
    db.execute(
        f"DELETE FROM checker_todos WHERE project_id=? AND upload_id=? "
        f"AND node_id IN ({placeholders})",
        [project_id, upload_id, *node_ids],
    )
    db.commit()
    db.close()


def replace_managed_adapter(source, project_id, checker_key, block):
    marker_id = re.escape(f"{project_id}:{checker_key}")
    pattern = re.compile(
        rf"(?:\n)?# >>> KG_ADAPTER:{marker_id}\n.*?# <<< KG_ADAPTER:{marker_id}\n?",
        re.DOTALL,
    )
    cleaned = pattern.sub("\n", source).rstrip()
    return f"{cleaned}\n\n{block}" if cleaned else block


def write_adapter(project_id, node, code_path):
    target = resolve_signal_code_path(code_path)
    original = target.read_text(encoding="utf-8")
    block = build_adapter_source(project_id, node)
    updated = replace_managed_adapter(
        original, project_id, (node.get("properties") or {})["checker_key"], block
    )
    compile(updated, str(target), "exec")
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=target.parent, prefix=f".{target.name}.", delete=False
        ) as temporary:
            temporary.write(updated)
            temporary.flush()
            os.fsync(temporary.fileno())
            temp_name = temporary.name
        os.chmod(temp_name, target.stat().st_mode)
        os.replace(temp_name, target)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)
    return block


def update_adapter_node_status(project_id, node_id, status, code_path, error=""):
    now = datetime.utcnow().isoformat()
    properties = {
        "adapter_status": status,
        "adapter_code_path": code_path,
        "adapter_generated_at": now,
        "adapter_error": error,
    }
    run_cypher(
        "MATCH (n {project_id: $pid, node_id: $node_id}) SET n += $properties",
        {"pid": project_id, "node_id": node_id, "properties": properties},
    )


def write_confirmed_adapters(project_id, graph):
    code_path = project_signal_code_path(project_id)
    results = []
    for node in graph.get("nodes", []):
        if node.get("label") != "Checker":
            continue
        if (node.get("properties") or {}).get("registered_checker_reference"):
            continue
        checker_key = (node.get("properties") or {}).get("checker_key", "")
        try:
            write_adapter(project_id, node, code_path)
            status, error = "implementation_required", ""
        except Exception as exc:
            status, error = "write_failed", str(exc)
        update_adapter_node_status(project_id, node["id"], status, code_path, error)
        results.append({
            "checker_key": checker_key,
            "status": status,
            "code_path": code_path,
            "error": error,
        })
    return results


def generate_node_id():
    """Generate the opaque identifier used for every newly persisted node."""
    return f"node_{uuid.uuid4()}"


def remap_graph_node_ids(graph, external_node_ids=None):
    """Assign generated IDs to a new graph and rewrite all edge references."""
    diagnostics = list(graph.get("signal_diagnostics", []))
    external_node_ids = set(external_node_ids or [])
    graph = normalize_graph_data({
        "nodes": [dict(node) for node in graph.get("nodes", [])],
        "edges": [dict(edge) for edge in graph.get("edges", [])],
    }, external_node_ids=external_node_ids)
    id_map = {node["id"]: generate_node_id() for node in graph["nodes"]}
    remapped_nodes = [{**node, "id": id_map[node["id"]]} for node in graph["nodes"]]
    remapped_edges = [
        {**edge, "source": id_map.get(edge["source"], edge["source"]),
         "target": id_map.get(edge["target"], edge["target"])}
        for edge in graph["edges"]
    ]
    result = {"nodes": remapped_nodes, "edges": remapped_edges}
    if diagnostics:
        result["signal_diagnostics"] = [
            {**item, "node_id": id_map.get(item.get("node_id"), item.get("node_id"))}
            for item in diagnostics
        ]
        result["signal_suggestions"] = [
            {**item["suggestion"],
             "node_id": id_map.get(item["suggestion"].get("node_id"), item["suggestion"].get("node_id"))}
            for item in diagnostics if item.get("suggestion")
        ]
    return result


NODE_ALIAS_MAP = {
    "WeldingDefect": {
        "porosity": "porosity",
        "defectporosity": "porosity",
        "气孔": "porosity",
        "孔隙": "porosity",
        "烧穿": "burnthrough",
        "burnthrough": "burnthrough",
        "burnthroughdefect": "burnthrough",
        "defectburnthrough": "burnthrough",
        "未熔合": "lackoffusion",
        "lackoffusion": "lackoffusion",
        "defectlackoffusion": "lackoffusion",
        "变形": "warping",
        "warping": "warping",
        "飞溅": "spatter",
        "spatter": "spatter",
        "弧坑裂纹": "cratercracks",
        "cratercracks": "cratercracks",
    },
    "DetectionMethod": {
        "多模态融合": "multimodalfusion",
        "多模态融合检测": "multimodalfusion",
        "multimodalfusion": "multimodalfusion",
        "multimodalanomalydetection": "multimodalfusion",
        "methodmultimodal": "multimodalfusion",
        "methodmultimodalfusion": "multimodalfusion",
        "methodmultimodalanomalydetection": "multimodalfusion",
        "methodlatemultimodal": "multimodalfusion",
        "methodlatefusionmultimodal": "multimodalfusion",
    },
    "Feature": {
        "auc": "auc",
        "auc指标": "auc",
        "auc评分": "auc",
        "aucmetric": "auc",
        "featureauc": "auc",
        "featureaucscore": "auc",
    },
}


def normalize_node_text(value):
    """Normalize ids/names for deterministic graph node merging."""
    value = str(value or "").strip().lower()
    for old, new in (
        ("_", ""),
        ("-", ""),
        (" ", ""),
        ("/", ""),
        ("(", ""),
        (")", ""),
        ("w/", "with"),
    ):
        value = value.replace(old, new)
    for prefix in ("defect", "method", "feature"):
        if value.startswith(prefix) and len(value) > len(prefix):
            without_prefix = value[len(prefix):]
            if without_prefix in {"porosity", "burnthrough", "lackoffusion", "multimodalfusion", "auc", "aucscore"}:
                value = without_prefix
    return value


def canonical_node_key(node):
    """Return a stable merge key, with Checker treated as a protected method."""
    label = node.get("label", "Entity")
    if label == "Checker" and is_checker_node(node):
        label = "DetectionMethod"
    candidates = [
        normalize_node_text(node.get("name")),
        normalize_node_text(node.get("id")),
    ]
    aliases = NODE_ALIAS_MAP.get(label, {})
    for candidate in candidates:
        if candidate in aliases:
            return f"{label}:{aliases[candidate]}"
    return f"{label}:{candidates[0] or candidates[1]}"


CHECKER_PROTECTED_PROPERTIES = {
    "checker_key", "input_field", "low_threshold", "high_threshold",
    "drop_threshold", "energy_threshold", "confidence_threshold",
}


def is_checker_node(node):
    return bool(str((node.get("properties") or {}).get("checker_key") or "").strip())


def merge_node_properties(base_node, incoming_node):
    """Merge properties while preserving checker identity and routing semantics."""
    base_props = dict(base_node.get("properties") or {})
    incoming_props = dict(incoming_node.get("properties") or {})
    checker_node = base_node if is_checker_node(base_node) else incoming_node if is_checker_node(incoming_node) else None
    base_accepts = base_props.get("accepted_signals", None)
    incoming_accepts = incoming_props.get("accepted_signals", None)
    merged = {**base_props, **incoming_props}
    if base_accepts is None or incoming_accepts is None:
        merged.pop("accepted_signals", None)
    elif isinstance(base_accepts, list) and isinstance(incoming_accepts, list):
        merged["accepted_signals"] = list(dict.fromkeys(base_accepts + incoming_accepts))
    if checker_node:
        checker_props = checker_node.get("properties") or {}
        for key in CHECKER_PROTECTED_PROPERTIES:
            if key in checker_props:
                merged[key] = checker_props[key]
            else:
                merged.pop(key, None)
    return merged


def choose_node_name(current, candidate):
    """Prefer Chinese display names, then the more readable/specific name."""
    current = current or ""
    candidate = candidate or ""
    if not current:
        return candidate
    if not candidate:
        return current
    current_has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in current)
    candidate_has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in candidate)
    if candidate_has_cjk and not current_has_cjk:
        return candidate
    if current_has_cjk and not candidate_has_cjk:
        return current
    return candidate if len(candidate) > len(current) else current


def merge_graph_data(graphs, external_node_ids=None):
    """Merge graph chunks and deduplicate semantically equivalent nodes/edges."""
    merged_nodes = {}
    merged_edges = {}
    node_key_by_id = {}
    external_node_ids = set(external_node_ids or [])

    for graph in graphs:
        for node in graph.get("nodes", []):
            node_key = canonical_node_key(node)
            if node_key in merged_nodes and is_checker_node(node) and is_checker_node(merged_nodes[node_key]):
                node_key = f"{node_key}:checker:{node['id']}"
            node_key_by_id[node["id"]] = node_key
            if node_key not in merged_nodes:
                merged_nodes[node_key] = {
                    # Keep an existing representative ID. New ingestion paths
                    # perform one UUID remap after all chunk merging is done.
                    "id": node["id"],
                    "label": node.get("label", "Entity"),
                    "name": node.get("name", node["id"]),
                    "properties": dict(node.get("properties", {})),
                }
                merged_nodes[node_key]["properties"].setdefault("merged_from", [])
            else:
                existing = merged_nodes[node_key]
                if is_checker_node(node) and not is_checker_node(existing):
                    merged_from = existing["properties"].get("merged_from", [])
                    existing.update({"id": node["id"], "label": node.get("label", "Entity"),
                                     "name": node.get("name", node["id"])})
                    existing["properties"] = merge_node_properties(existing, node)
                    existing["properties"]["merged_from"] = merged_from
                else:
                    existing["label"] = existing.get("label") or node.get("label", "Entity")
                    existing["name"] = choose_node_name(existing.get("name"), node.get("name", node["id"]))
                    existing["properties"] = merge_node_properties(existing, node)
            merged_from = merged_nodes[node_key]["properties"].setdefault("merged_from", [])
            if node["id"] not in merged_from:
                merged_from.append(node["id"])

        for edge in graph.get("edges", []):
            source_key = node_key_by_id.get(edge["source"])
            target_key = node_key_by_id.get(edge["target"])
            source_external = edge["source"] in external_node_ids
            target_external = edge["target"] in external_node_ids
            if (not source_key and not source_external) or (not target_key and not target_external):
                continue
            if source_key and target_key and source_key == target_key:
                continue
            props = dict(edge.get("properties", {}))
            source_id = edge["source"] if source_external else merged_nodes[source_key]["id"]
            target_id = edge["target"] if target_external else merged_nodes[target_key]["id"]
            edge_key = (
                source_id,
                target_id,
                edge["type"],
                json.dumps(props, ensure_ascii=False, sort_keys=True),
            )
            if edge_key not in merged_edges:
                merged_edges[edge_key] = {
                    "source": source_id,
                    "target": target_id,
                    "type": edge["type"],
                    "properties": props,
                }

    merged_graph = normalize_graph_data({
        "nodes": list(merged_nodes.values()),
        "edges": list(merged_edges.values()),
    }, external_node_ids=external_node_ids)
    diagnostics = validate_ai_signal_selections(merged_graph["nodes"], infer_missing=False)
    if diagnostics:
        merged_graph["signal_diagnostics"] = diagnostics
    return merged_graph


def build_llm_node_merge_prompts(graph):
    """Build prompts that ask the LLM for merge groups only, not a rewritten graph."""
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    degree_by_id = {node["id"]: 0 for node in nodes}
    for edge in edges:
        if edge.get("source") in degree_by_id:
            degree_by_id[edge["source"]] += 1
        if edge.get("target") in degree_by_id:
            degree_by_id[edge["target"]] += 1

    compact_nodes = []
    for node in nodes:
        properties = node.get("properties", {})
        compact_nodes.append({
            "id": node["id"],
            "label": node.get("label", "Entity"),
            "name": node.get("name", node["id"]),
            "properties": {
                key: properties[key]
                for key in list(properties.keys())[:6]
                if key not in {"project_id", "node_id"}
            },
            "degree": degree_by_id.get(node["id"], 0),
        })

    system_prompt = f"""你是知识图谱节点融合助手。请判断哪些节点表达同一个真实概念，并只返回 JSON。

重要规则：
1. 只输出 JSON，不要解释，不要使用 markdown。
2. 只返回需要合并的节点组；不需要合并的节点不要返回。
3. 默认只能合并 label 完全相同的节点。
4. 可以合并同义词、英文/中文翻译、缩写、不同 id 表达的同一概念。
5. 不要因为两个节点有关联、同属一个样本或名称里包含相同词就合并。
6. 不要合并 Sample 与 WeldingDefect、Feature 与 DetectionMethod 等不同类型节点。
7. label 相同只是必要条件，不是合并理由。绝对不能把某个 label 的所有节点放在一组。
8. 每个组内的所有节点必须指向同一个具体概念；如果理由是“不合并”、“概念不同”或“无明确同义关系”，该组必须完全不返回。
9. properties.checker_key 非空的节点是受保护检查器；两个检查器永远不得合并。
10. 一个检查器可与同义的普通检测方法合并，但必须把检查器 ID 放在 node_ids 首位。
11. 合并不得修改或伪造 checker_key、input_field、阈值等检查器受保护属性。
12. accepted_signals 合并语义：任一节点未配置即保持未配置（接收全部）；否则对已知键取去重并集，空数组参与并集。不得使用通配符或任意代码。

{build_signal_prompt_catalog()}

错误示例（不得返回）：
{{"node_ids": ["重构误差", "视频特征", "时间窗口平滑"], "reason": "都是 Feature，但概念不同"}}

正确示例（可返回）：
{{"node_ids": ["porosity", "weld_porosity", "气孔"], "reason": "都表示焊缝气孔这一具体缺陷"}}

返回格式：
{{
  "groups": [
    {{"node_ids": ["node_a", "node_b"], "reason": "它们是同一概念的不同写法"}}
  ]
}}"""

    user_prompt = f"""请从以下节点中找出语义重复、同义或翻译关系的节点组。

节点 JSON：
{json.dumps(compact_nodes, ensure_ascii=False, default=str)}

请只返回 JSON。"""
    return system_prompt, user_prompt


def request_llm_node_merge_groups(client, model, graph):
    """Ask an OpenAI-compatible model to suggest duplicate node groups."""
    system_prompt, user_prompt = build_llm_node_merge_prompts(graph)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
        max_tokens=int(os.getenv("LLM_MERGE_MAX_TOKENS", "6000")),
        response_format={"type": "json_object"},
        **structured_llm_request_options(model),
    )
    choice = response.choices[0]
    if getattr(choice, "finish_reason", None) == "length":
        raise LLMTruncatedError("AI 节点融合返回内容被截断")
    return choice.message.content


def load_llm_merge_groups(content, graph, allow_cross_label=False):
    """Parse and validate LLM merge groups while dropping unsafe suggestions."""
    content = strip_json_markdown(content)
    try:
        data = json.loads(content)
    except json.JSONDecodeError as e:
        raise JsonParseError(f"AI 节点融合返回内容不是合法 JSON：{e.msg}", content) from e

    raw_groups = data.get("groups", data.get("merge_groups", []))
    if not isinstance(raw_groups, list):
        raise GraphValidationError("invalid_merge_groups", "AI 节点融合 JSON 缺少 groups 数组")

    node_by_id = {node["id"]: node for node in graph.get("nodes", [])}
    used_node_ids = set()
    valid_groups = []
    skipped_groups = []
    negative_reason_markers = (
        "不合并", "不应合并", "无需合并", "不需要合并",
        "概念不同", "不同概念", "名称不同", "可能指代不同",
        "没有明确同义", "无明确同义", "没有同义关系",
    )

    for idx, raw_group in enumerate(raw_groups, start=1):
        if not isinstance(raw_group, dict):
            skipped_groups.append({"index": idx, "reason": "group 不是对象"})
            continue
        node_ids = raw_group.get("node_ids", raw_group.get("nodes", []))
        if not isinstance(node_ids, list):
            skipped_groups.append({"index": idx, "reason": "node_ids 不是数组"})
            continue

        deduped_ids = []
        for node_id in node_ids:
            node_id = str(node_id)
            if node_id not in deduped_ids:
                deduped_ids.append(node_id)

        missing_ids = [node_id for node_id in deduped_ids if node_id not in node_by_id]
        if missing_ids:
            skipped_groups.append({
                "index": idx,
                "reason": "包含不存在节点",
                "node_ids": deduped_ids,
                "missing_node_ids": missing_ids,
            })
            continue
        if len(deduped_ids) < 2:
            skipped_groups.append({"index": idx, "reason": "少于 2 个节点", "node_ids": deduped_ids})
            continue
        if any(node_id in used_node_ids for node_id in deduped_ids):
            skipped_groups.append({"index": idx, "reason": "节点已出现在其他合并组", "node_ids": deduped_ids})
            continue

        labels = {node_by_id[node_id].get("label", "Entity") for node_id in deduped_ids}
        checker_nodes = [node_by_id[node_id] for node_id in deduped_ids if is_checker_node(node_by_id[node_id])]
        if len(checker_nodes) > 1:
            skipped_groups.append({"index": idx, "reason": "检查器节点之间禁止合并", "node_ids": deduped_ids})
            continue
        checker_method_merge = len(checker_nodes) == 1 and labels <= {"Checker", "DetectionMethod"}
        if len(labels) > 1 and not allow_cross_label and not checker_method_merge:
            skipped_groups.append({"index": idx, "reason": "跨实体类型合并被拒绝", "node_ids": deduped_ids})
            continue

        raw_reason = raw_group.get("reason")
        reason = "" if raw_reason is None else str(raw_reason).strip()
        if any(marker in reason for marker in negative_reason_markers):
            skipped_groups.append({
                "index": idx,
                "reason": "LLM 理由明确表示这些节点不应合并",
                "node_ids": deduped_ids,
            })
            continue

        used_node_ids.update(deduped_ids)
        ordered_ids = deduped_ids
        if checker_nodes:
            checker_id = checker_nodes[0]["id"]
            ordered_ids = [checker_id] + [node_id for node_id in deduped_ids if node_id != checker_id]
        valid_groups.append({"node_ids": ordered_ids, "reason": reason})

    return valid_groups, skipped_groups


def merge_graph_data_with_groups(graph, groups):
    """Merge graph nodes using validated LLM-proposed groups."""
    group_by_node_id = {}
    group_meta_by_key = {}
    for group_idx, group in enumerate(groups):
        group_key = f"group_{group_idx}"
        group_meta_by_key[group_key] = group
        for node_id in group["node_ids"]:
            group_by_node_id[node_id] = group_key

    merged_nodes = {}
    node_key_by_id = {}

    for node in graph.get("nodes", []):
        node_id = node["id"]
        group_key = group_by_node_id.get(node_id)
        node_key = group_key or f"node:{node_id}"
        node_key_by_id[node_id] = node_key

        if node_key not in merged_nodes:
            if group_key:
                representative_id = group_meta_by_key[group_key]["node_ids"][0]
                merged_id = representative_id
            else:
                merged_id = node_id
            merged_nodes[node_key] = {
                "id": merged_id,
                "label": node.get("label", "Entity"),
                "name": node.get("name", node_id),
                "properties": dict(node.get("properties", {})),
            }
            merged_nodes[node_key]["properties"].setdefault("merged_from", [])
        else:
            existing = merged_nodes[node_key]
            existing["name"] = choose_node_name(existing.get("name"), node.get("name", node_id))
            existing["properties"] = merge_node_properties(existing, node)

        merged_from = merged_nodes[node_key]["properties"].setdefault("merged_from", [])
        if node_id not in merged_from:
            merged_from.append(node_id)
        if group_key and group_meta_by_key[group_key].get("reason"):
            merged_nodes[node_key]["properties"]["llm_merge_reason"] = group_meta_by_key[group_key]["reason"]

    # The first node id in each reviewed group is the user-selected
    # representative. Ensure all of its identity fields and conflicting
    # properties win regardless of the original graph traversal order.
    source_node_by_id = {node["id"]: node for node in graph.get("nodes", [])}
    for group_key, group in group_meta_by_key.items():
        representative_id = group["node_ids"][0]
        representative = source_node_by_id[representative_id]
        merged_node = merged_nodes[group_key]
        merged_from = merged_node["properties"].get("merged_from", [])
        merge_reason = merged_node["properties"].get("llm_merge_reason")
        merged_accepts_present = "accepted_signals" in merged_node["properties"]
        merged_accepts = merged_node["properties"].get("accepted_signals")
        merged_node.update({
            "id": representative_id,
            "label": representative.get("label", "Entity"),
            "name": representative.get("name", representative_id),
        })
        merged_node["properties"].update(representative.get("properties", {}))
        if merged_accepts_present:
            merged_node["properties"]["accepted_signals"] = merged_accepts
        else:
            merged_node["properties"].pop("accepted_signals", None)
        merged_node["properties"]["merged_from"] = merged_from
        if merge_reason:
            merged_node["properties"]["llm_merge_reason"] = merge_reason

    merged_edges = {}
    for edge in graph.get("edges", []):
        source_key = node_key_by_id.get(edge["source"])
        target_key = node_key_by_id.get(edge["target"])
        if not source_key or not target_key or source_key == target_key:
            continue
        props = dict(edge.get("properties", {}))
        edge_key = (
            merged_nodes[source_key]["id"],
            merged_nodes[target_key]["id"],
            edge["type"],
            json.dumps(props, ensure_ascii=False, sort_keys=True),
        )
        if edge_key not in merged_edges:
            merged_edges[edge_key] = {
                "source": merged_nodes[source_key]["id"],
                "target": merged_nodes[target_key]["id"],
                "type": edge["type"],
                "properties": props,
            }

    merged_graph = normalize_graph_data({
        "nodes": list(merged_nodes.values()),
        "edges": list(merged_edges.values()),
    })
    diagnostics = validate_ai_signal_selections(merged_graph["nodes"], infer_missing=False)
    if diagnostics:
        merged_graph["signal_diagnostics"] = diagnostics
    return merged_graph


def split_text_chunks(text, chunk_chars=1200, overlap_chars=120, max_chunks=48):
    """Split all text near paragraph/sentence boundaries with bounded overlap."""
    if chunk_chars <= 0:
        raise ValueError("chunk_chars must be greater than 0")
    if overlap_chars < 0:
        raise ValueError("overlap_chars must be greater than or equal to 0")
    if overlap_chars >= chunk_chars:
        raise ValueError("overlap_chars must be smaller than chunk_chars")
    if max_chunks <= 0:
        raise ValueError("max_chunks must be greater than 0")
    if len(text) <= chunk_chars:
        return [text]

    boundary_groups = (("\n\n",), ("\n",), ("。", "！", "？", "；", ".", "!", "?", ";"))
    chunks = []
    start = 0
    while start < len(text) and len(chunks) < max_chunks:
        hard_end = min(start + chunk_chars, len(text))
        end = hard_end
        if hard_end < len(text):
            search_start = start + int(chunk_chars * 0.75)
            for delimiters in boundary_groups:
                candidates = [text.rfind(delimiter, search_start, hard_end) for delimiter in delimiters]
                boundary = max(candidates)
                if boundary >= search_start:
                    delimiter_length = max(
                        len(delimiter) for delimiter in delimiters
                        if text.startswith(delimiter, boundary)
                    )
                    end = boundary + delimiter_length
                    break
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = max(start + 1, end - overlap_chars)
    if end < len(text):
        raise ValueError(
            f"文本超过最大分块容量：LLM_MAX_CHUNKS={max_chunks}，请增大该配置或缩短文档"
        )
    return chunks


def strip_json_markdown(content):
    """Remove optional markdown fences around a JSON response."""
    content = (content or "").strip()
    if "```json" in content:
        return content.split("```json", 1)[1].split("```", 1)[0].strip()
    if "```" in content:
        return content.split("```", 1)[1].split("```", 1)[0].strip()
    return content


def reuse_external_checker_nodes(data, external_checker_ids_by_key=None):
    """Replace AI-redeclared Checker nodes with their real project node IDs."""
    checker_ids = external_checker_ids_by_key or {}
    if not checker_ids or not isinstance(data, dict):
        return data

    replacements = {}
    filtered_nodes = []
    for node in data.get("nodes", []):
        properties = node.get("properties") or {} if isinstance(node, dict) else {}
        checker_key = properties.get("checker_key")
        if (
            isinstance(node, dict)
            and node.get("label") == "Checker"
            and checker_key in checker_ids
            and node.get("id")
        ):
            replacements[node["id"]] = checker_ids[checker_key]
            continue
        filtered_nodes.append(node)

    if not replacements:
        return data
    data = dict(data)
    data["nodes"] = filtered_nodes
    data["edges"] = [
        {
            **edge,
            "source": replacements.get(edge.get("source"), edge.get("source")),
            "target": replacements.get(edge.get("target"), edge.get("target")),
        } if isinstance(edge, dict) else edge
        for edge in data.get("edges", [])
    ]
    return data


def normalize_ai_checker_candidates(data, external_data_type_ids=None):
    """Normalize legacy method-shaped executable candidates before validation."""
    if not isinstance(data, dict):
        return data
    nodes = data.get("nodes", [])
    checker_ids = set()
    data_type_ids = set(external_data_type_ids or []) | {
        node.get("id") for node in nodes
        if isinstance(node, dict) and node.get("label") == "DataType"
    }
    normalized_nodes = []
    for node in nodes:
        if not isinstance(node, dict):
            normalized_nodes.append(node)
            continue
        properties = node.get("properties") or {}
        has_checker_contract = all(
            properties.get(key) for key in (
                "checker_key", "input_field", "outputs", "implementation_spec",
            )
        )
        if node.get("label") == "DetectionMethod" and has_checker_contract:
            node = {**node, "label": "Checker"}
        if node.get("label") == "Checker":
            checker_ids.add(node.get("id"))
        normalized_nodes.append(node)

    normalized_edges = []
    for edge in data.get("edges", []):
        if not isinstance(edge, dict):
            normalized_edges.append(edge)
            continue
        if edge.get("source") in checker_ids and edge.get("type") in {"CAN_DETECT", "HAS_FEATURE"}:
            edge = {**edge, "type": "SIGNALS_TO"}
        elif (
            edge.get("source") in checker_ids
            and edge.get("target") in data_type_ids
            and edge.get("type") == "USES_MODALITY"
        ):
            edge = {
                **edge,
                "source": edge["target"],
                "target": edge["source"],
                "type": "FEEDS_CHECKER",
            }
        normalized_edges.append(edge)

    normalized = dict(data)
    if "nodes" in data:
        normalized["nodes"] = normalized_nodes
    if "edges" in data:
        normalized["edges"] = normalized_edges
    return normalized


def load_graph_json(
    content, drop_invalid_edges=False, external_node_ids=None,
    external_checker_ids_by_key=None, external_data_type_ids=None,
):
    """Parse and normalize graph JSON returned by the LLM."""
    content = strip_json_markdown(content)
    if not content:
        raise JsonParseError("AI 返回内容为空，请重试或调整提示词", content)

    try:
        data = json.loads(content)
    except json.JSONDecodeError as e:
        raise JsonParseError(f"AI 返回内容不是合法 JSON：{e.msg}", content) from e
    data = reuse_external_checker_nodes(data, external_checker_ids_by_key)
    data = normalize_ai_checker_candidates(data, external_data_type_ids)
    return normalize_graph_data(data, drop_invalid_edges=drop_invalid_edges,
                                validate_signal_filters=True, external_node_ids=external_node_ids)


def build_signal_prompt_catalog():
    """Render the complete trusted catalog and routing protocol for every AI path."""
    rows = []
    for item in signal_catalog_details():
        rows.append(
            f"- key={item['key']}；中文描述={item['description_zh']}；来源检查器={item['checker_key']}"
            f"（{item['checker_description']}）；业务含义={item['business_meaning']}；"
            f"典型触发={item['typical_trigger']}；严重度={item['severity_meaning']}；传播机制={item['propagation']}"
        )
    return """当前已实现 Checker 的受信任信号目录：
{catalog}

精确过滤协议：
- 节点未配置 properties.accepted_signals：接收全部信号。
- accepted_signals=[]：拒绝全部信号。
- 非空数组：仅接收与数组中稳定 key 精确相等的信号。
- 不匹配信号不激活节点，也不再沿该节点继续传播。
- 禁止通配符、正则、表达式或任意代码。
- 不要仅凭节点名称猜测或虚构目录外信号。只有同时创建了能够发射该 key 的 Checker 候选时，才可在下游节点中使用目录外 key。
""".format(catalog="\n".join(rows))


def build_extraction_signal_prompt_catalog():
    """Render the compact signal facts needed during document extraction."""
    rows = [
        f"- {item['key']}：{item['description_zh']}（Checker: {item['checker_key']}）"
        for item in signal_catalog_details()
    ]
    return """可引用的已实现信号：
{catalog}

accepted_signals 规则：缺失表示接收全部，[] 表示全部拒绝，非空数组只能使用上述 key，
或使用本次新建 Checker 的 outputs；禁止猜测目录外 key。""".format(catalog="\n".join(rows))


def build_project_checker_context(graph):
    """Expose real checker and DataType identities as reusable LLM endpoints."""
    checker_nodes = []
    checker_ids = set()
    data_type_nodes = []
    data_type_ids = set()
    outputs_by_checker = {item["key"]: item["outputs"] for item in checker_catalog()}
    for node in graph.get("nodes", []):
        if node.get("label") == "DataType":
            data_type_ids.add(node["id"])
            data_type_nodes.append({
                "id": node["id"], "label": "DataType",
                "name": node.get("name", node["id"]),
                "properties": node.get("properties") or {},
            })
        if not is_checker_node(node):
            continue
        properties = node.get("properties") or {}
        checker_ids.add(node["id"])
        checker_nodes.append({
            "id": node["id"], "label": node.get("label", "Checker"),
            "name": node.get("name", node["id"]), "checker_key": properties.get("checker_key"),
            "input_field": properties.get("input_field"),
            # Prefer the live registry, but keep graph-declared outputs available
            # during review before a generated Adapter has been implemented and
            # loaded by a backend restart.
            "outputs": outputs_by_checker.get(
                properties.get("checker_key"),
                properties.get("outputs") if isinstance(properties.get("outputs"), list) else [],
            ),
            "thresholds": {key: value for key, value in properties.items() if key.endswith("_threshold")},
        })
    routing_edges = [
        {"source": edge["source"], "target": edge["target"], "type": edge["type"]}
        for edge in graph.get("edges", [])
        if edge.get("type") in {"FEEDS_CHECKER", "SIGNALS_TO"}
        and (edge.get("source") in checker_ids | data_type_ids
             or edge.get("target") in checker_ids | data_type_ids)
    ]
    return {"checker_nodes": checker_nodes, "data_type_nodes": data_type_nodes,
            "signals_to_edges": [edge for edge in routing_edges if edge["type"] == "SIGNALS_TO"],
            "routing_edges": routing_edges,
            "external_node_ids": sorted(checker_ids | data_type_ids)}


def build_checker_context_prompt(checker_context):
    checker_context = checker_context or {}
    context = {
        "checker_nodes": checker_context.get("checker_nodes", []),
        "data_type_nodes": checker_context.get("data_type_nodes", []),
    }
    if not context["checker_nodes"] and not context["data_type_nodes"]:
        return "当前项目没有可直接引用的已注册检查器或 DataType 节点。"
    return f"""当前项目已存在、可直接引用的节点上下文：
{json.dumps(context, ensure_ascii=False)}

强制要求：
- 已有 Checker/DataType 必须直接使用其真实 id 作为 edge 端点，不得在 nodes 中重新生成、复制或修改；只有新的数据模态才创建 DataType。
- 数据输入使用 DataType -[FEEDS_CHECKER]-> Checker，运行时结果传播统一使用 SIGNALS_TO。
- 新 Feature 的 accepted_signals 命中某 Checker outputs 时，必须生成该 Checker -[SIGNALS_TO]-> Feature。
- Checker 的直接可观测结果建成 Feature；多个 Feature 汇聚解释后才使用 Anomaly；工艺、材料和环境致因使用 ProcessFactor。
- Checker 默认通过 Feature/ProcessFactor/Anomaly 再连接 WeldingDefect；只有明确直接分类时才可直连并设置 direct_defect_output=true。
- HAS_FEATURE 和 CAN_DETECT 只用于不参与运行时传播的静态知识。
"""


def finalize_extracted_signal_routes(graph, checker_context=None):
    """Make direct Checker outputs concrete Feature routes after LLM extraction."""
    checker_outputs = {}
    for checker in (checker_context or {}).get("checker_nodes", []):
        outputs = checker.get("outputs")
        if checker.get("id") and isinstance(outputs, list):
            checker_outputs[checker["id"]] = {
                key.strip() for key in outputs if isinstance(key, str) and key.strip()
            }
    for node in graph.get("nodes", []):
        if not is_checker_node(node):
            continue
        outputs = (node.get("properties") or {}).get("outputs")
        if isinstance(outputs, list):
            checker_outputs[node["id"]] = {
                key.strip() for key in outputs if isinstance(key, str) and key.strip()
            }

    node_by_id = {node["id"]: node for node in graph.get("nodes", [])}
    rewritten_edges = []
    for edge in graph.get("edges", []):
        target = node_by_id.get(edge.get("target"))
        if edge.get("type") != "CAN_DETECT" or not target or target.get("label") != "Feature":
            rewritten_edges.append(edge)
            continue
        accepted = (target.get("properties") or {}).get("accepted_signals")
        accepted_set = set(accepted) if isinstance(accepted, list) else set()
        matching_checker_ids = [
            checker_id for checker_id, outputs in checker_outputs.items()
            if outputs & accepted_set
        ]
        if edge.get("source") in matching_checker_ids:
            matching_checker_ids = [edge["source"]]
        if not matching_checker_ids:
            rewritten_edges.append(edge)
            continue
        rewritten_edges.extend({
            "source": checker_id,
            "target": edge["target"],
            "type": "SIGNALS_TO",
            "properties": {
                **(edge.get("properties") or {}),
                "generated_from": "CAN_DETECT",
            },
        } for checker_id in matching_checker_ids)
    graph["edges"] = rewritten_edges

    for edge in graph.get("edges", []):
        outputs = checker_outputs.get(edge.get("source"), set())
        target = node_by_id.get(edge.get("target"))
        if edge.get("type") != "SIGNALS_TO" or not outputs or not target:
            continue
        accepted = (target.get("properties") or {}).get("accepted_signals")
        accepted_set = set(accepted) if isinstance(accepted, list) else set()
        if target.get("label") == "Anomaly" and outputs & accepted_set:
            # A raw Checker result is an observable Feature. Anomaly is reserved
            # for a later aggregation/interpretation layer.
            target["label"] = "Feature"

    existing = {
        (edge.get("source"), edge.get("target"), edge.get("type"))
        for edge in graph.get("edges", [])
    }
    for target in graph.get("nodes", []):
        if target.get("label") != "Feature":
            continue
        accepted = (target.get("properties") or {}).get("accepted_signals")
        if not isinstance(accepted, list) or not accepted:
            continue
        accepted_set = set(accepted)
        for checker_id, outputs in checker_outputs.items():
            identity = (checker_id, target["id"], "SIGNALS_TO")
            if not outputs & accepted_set or identity in existing:
                continue
            graph.setdefault("edges", []).append({
                "source": checker_id,
                "target": target["id"],
                "type": "SIGNALS_TO",
                "properties": {"generated_from": "accepted_signals"},
            })
            existing.add(identity)
    deduped_edges = []
    seen_edges = set()
    for edge in graph.get("edges", []):
        identity = (
            edge.get("source"), edge.get("target"), edge.get("type"),
            json.dumps(edge.get("properties") or {}, ensure_ascii=False, sort_keys=True),
        )
        if identity in seen_edges:
            continue
        seen_edges.add(identity)
        deduped_edges.append(edge)
    graph["edges"] = deduped_edges
    return graph


def build_extraction_prompts(text, schema_def=None, repair_instruction=None, checker_context=None):
    """Build extraction prompts for graph JSON."""
    schema_instruction = "未提供额外图谱定义，请优先使用系统提示中的焊接缺陷检测知识图谱类型。"
    if schema_def and schema_def.strip():
        schema_instruction = f"""
用户提供了以下图谱定义说明，请在不违反运行时信号协议的前提下提取实体和关系：
---
{schema_def}
---
兼容性覆盖规则：旧定义中的 DetectionMethod 和 CAN_DETECT 仅表示不参与运行时的静态方法知识。
凡是读取 DataType、执行特征提取/阈值规则/分类判断并产生 Feature 或缺陷信号的具体检测逻辑，
必须建模为 Checker、FEEDS_CHECKER 和 SIGNALS_TO；此规则优先于上方旧定义。
"""

    system_prompt = f"""你是焊接缺陷检测知识图谱构建专家。请从用户文本中抽取实体和关系，并严格返回 JSON，不要输出解释性文字。

{build_extraction_signal_prompt_catalog()}

{build_checker_context_prompt(checker_context)}

实体类型优先使用：
- WeldingDefect：焊接缺陷类别，如气孔、裂纹、未焊透、夹渣、咬边、烧穿。
- Sample：一次焊接样本或实验样本。
- DataType：统一表示图片、电压、电流、声音及其他数据模态；禁止使用 ImageData、VoltageSignal、CurrentSignal、SoundSignal 等专用类别。
- DetectionMethod：仅表示论文、标准或知识描述中的抽象方法类别，不执行代码、不产生运行时信号。具体的图像处理、时序特征提取、阈值规则、分类器或检测算法必须建模为 Checker，而不是 DetectionMethod。
- ProcessFactor：焊接参数设定、材料、保护气体、表面状态等致因工艺条件；可通过 accepted_signals 接收 Checker 信号并继续向缺陷传播。
- Feature：文本明确支持的、可由输入直接观测或计算的具体检测结果，如电压过高、电流跌落、波形异常、频谱峰值或图像气孔置信度。不要创建“焊接特征”“异常特征”“检测结果”等无法计算、无法解释或与信号无关的空泛 Feature。
- Anomaly：由一个或多个 Feature 进一步汇聚、组合或解释得到的复合异常状态；不得用来替代 Checker 的直接 Feature 输出。
- Checker：从 DataType 输入中检测条件并发射稳定信号 key 的 Python 检查器。

关系类型优先使用：
- FEEDS_CHECKER：DataType 向检查器提供输入数据，不负责传播检查结果。
- SIGNALS_TO：检查器输出或已激活节点向下游 ProcessFactor、Feature、Anomaly、WeldingDefect 传播信号；运行时关系默认优先使用。
- BELONGS_TO：样本属于某类缺陷。
- HAS_IMAGE：样本包含图片数据。
- HAS_SIGNAL：样本包含波形数据。
- HAS_FEATURE：仅用于不参与运行时传播的静态特征归属；能使用 SIGNALS_TO 时不要使用它。
- MAY_CAUSE：工艺因素可能导致缺陷。
- CAN_DETECT：仅用于抽象 DetectionMethod 与缺陷类别之间不参与运行时的静态知识。不得用于具体算法到 Feature；具体算法必须是 Checker，并使用 SIGNALS_TO。
- USES_MODALITY：检测方法使用图片、电压、电流或声音等模态。

输出 JSON 格式：
{{
  "nodes": [
    {{"id": "data_voltage", "label": "DataType", "name": "电压数据", "properties": {{"modality": "voltage"}}}},
    {{"id": "checker_voltage_high", "label": "Checker", "name": "高电压检查器", "properties": {{"checker_key": "voltage_high_checker", "input_field": "voltage.value", "input_type": "float", "outputs": ["voltage.high"], "implementation_spec": "检测焊接电压是否高于文档规定阈值并返回 0~1 严重度"}}}},
    {{"id": "feature_voltage_high", "label": "Feature", "name": "焊接电压过高", "properties": {{"accepted_signals": ["voltage.high"], "accepted_signals_reason": "该可观测特征与检查器输出 voltage.high 精确对应", "description": "焊接电压超过正常范围的检测结果"}}}},
    {{"id": "defect_burnthrough", "label": "WeldingDefect", "name": "烧穿", "properties": {{"accepted_signals": ["voltage.high"]}}}}
  ],
  "edges": [
    {{"source": "data_voltage", "target": "checker_voltage_high", "type": "FEEDS_CHECKER", "properties": {{}}}},
    {{"source": "checker_voltage_high", "target": "feature_voltage_high", "type": "SIGNALS_TO", "properties": {{}}}},
    {{"source": "feature_voltage_high", "target": "defect_burnthrough", "type": "SIGNALS_TO", "properties": {{}}}}
  ]
}}

抽取要求：
1. 只返回一个合法 JSON 对象，不能使用 markdown 代码块。
2. 节点 id 使用英文小写和下划线，保证唯一。
3. 每个节点必须包含 id、label、name、properties。
4. 每条关系必须包含 source、target、type、properties。
5. 只抽取当前文本分块明确支持的具体概念；相同概念只创建一个节点，不重复展开同义表述。
6. properties 只保留有证据且审核需要的字段，description 使用一句短句，不复制原文。
7. 如果文本中出现图片路径、波形路径、采样窗口、采样率、缺陷标签，请写入 properties。
8. 如果文本只描述理论知识，也要抽取缺陷、特征和工艺因素。纯抽象方法类别可使用 DetectionMethod；只要方法包含输入模态、特征计算、阈值、规则或分类输出，就必须使用 Checker。
9. 不要只抽取“焊接缺陷”“检测方法”这类高层概念；优先抽取文本中的具体缺陷名称、具体检测方法、具体传感器/模态、具体特征指标和异常表现。
10. Feature 只表示文本明确支持且可观测、可计算、可解释的具体结果，例如电压过高、电流跌落、图像孔洞、频谱峰值、统计指标或异常分数。不得创建名称空泛、没有检测含义、没有文本依据或不能连接任何数据/Checker/下游实体的 Feature。
11. 不要编造输入文本之外的具体实验数值。
12. 关系的 source 和 target 必须引用本次 nodes 中声明的节点 id，或上方既有检查器/DataType 的真实 id。
13. 对新生成的 ProcessFactor、Feature、Anomaly、WeldingDefect 下游节点，只有能从受信任目录精确匹配信号，或本次同时创建了发射该 key 的 Checker 时，才写入 properties.accepted_signals，并在 accepted_signals_reason 说明依据。无法精确确定时省略该属性（表示接收全部），不要仅凭节点名称猜测或虚构信号。
14. 当前目录没有所需信号、且文本明确给出了输入模态与要检测的业务条件时，应创建新的 Checker 节点。checker_key 使用小写稳定标识；input_field 为点分隔输入路径；input_type 只能是 string、float、int、bool、json；outputs 为稳定信号 key 数组；implementation_spec 用中文明确说明开发者必须实现的条件、输出和严重度含义。
15. 保留现有节点属性结构，accepted_signals 必须位于 properties 中，以便现有属性编辑器继续修改。
16. 新 Checker 必须由对应 DataType 通过 FEEDS_CHECKER 输入，并通过 SIGNALS_TO 连接接受其 outputs 的下游节点。若下游是可直接观测或计算的异常结果，必须生成 Checker -> Feature；若是工艺设定、材料或环境致因条件才使用 ProcessFactor。Feature 的 accepted_signals 与 Checker outputs 有交集时，必须存在 Checker -[SIGNALS_TO]-> Feature。不得生成 Checker -> Anomaly 来替代这一级 Feature。
17. 新 Checker 默认不能只有 Checker -[SIGNALS_TO]-> WeldingDefect 的直连关系；应建立 Checker -> ProcessFactor/Feature/Anomaly -> WeldingDefect 的分层链路。只有文本明确表示 Checker 直接输出缺陷分类时，才可设置 properties.direct_defect_output=true 后直连缺陷。
18. 不得复制上方已有 Checker；文本没有明确业务依据时不要为了凑端点创建 Checker。
19. 当前输入只是文档的一小块。输出应紧凑完整，不要补写其他分块可能包含的知识。"""

    repair_section = ""
    if repair_instruction:
        repair_section = f"""

额外修复要求：
{repair_instruction}
"""

    user_prompt = f"""{schema_instruction}
{repair_section}

以下是需要分析的文本：
---
{text}
---

请提取实体和关系，返回 JSON。"""
    return system_prompt, user_prompt


def build_json_repair_prompts(content, error_message):
    """Build prompts to repair malformed JSON without re-extracting knowledge."""
    system_prompt = f"""你是 JSON 修复器。请只修复输入中的 JSON，使其成为合法的知识图谱 JSON 对象，不要新增输入中没有的知识。

{build_signal_prompt_catalog()}
修复时 accepted_signals 必须是稳定 key 字符串数组。目录外 key 只有在同一 JSON 中存在能够发射该 key 的 Checker 节点时才可保留；无法精确确定时删除该属性（表示接收全部），不要仅凭节点名称猜测信号。

返回格式必须为：
{
  "nodes": [],
  "edges": []
}

节点必须包含 id、label、name、properties。
关系必须包含 source、target、type、properties。"""

    user_prompt = f"""以下 JSON 无法被系统解析或校验。
错误信息：
{error_message}

原始内容：
---
{content}
---

请返回修复后的合法 JSON。"""
    return system_prompt, user_prompt


def request_json_repair(client, model, content, error_message):
    """Ask the LLM to repair malformed graph JSON once."""
    system_prompt, user_prompt = build_json_repair_prompts(content, error_message)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
        max_tokens=int(os.getenv("LLM_REPAIR_MAX_TOKENS", "8000")),
        response_format={"type": "json_object"},
        **structured_llm_request_options(model),
    )
    choice = response.choices[0]
    if getattr(choice, "finish_reason", None) == "length":
        raise LLMTruncatedError("AI 修复 JSON 返回内容被截断")
    return choice.message.content


def request_graph_extraction(client, model, text, schema_def=None, repair_instruction=None, checker_context=None):
    """Ask the LLM for graph JSON once."""
    system_prompt, user_prompt = build_extraction_prompts(
        text,
        schema_def,
        repair_instruction=repair_instruction,
        checker_context=checker_context,
    )
    max_tokens = int(os.getenv("LLM_MAX_TOKENS", "12000"))

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
        max_tokens=max_tokens,
        response_format={"type": "json_object"},
        **structured_llm_request_options(model),
    )
    choice = response.choices[0]
    if getattr(choice, "finish_reason", None) == "length":
        raise LLMTruncatedError("AI 返回内容被截断", choice.message.content)
    return choice.message.content


def split_truncated_text(text, overlap_chars):
    """Bisect one failed extraction window for a single bounded retry."""
    midpoint = len(text) // 2
    overlap_chars = max(0, min(overlap_chars, max(0, midpoint // 2)))
    left_end = midpoint + overlap_chars // 2
    right_start = midpoint - (overlap_chars - overlap_chars // 2)
    return [text[:left_end], text[right_start:]]


def extract_entities_single_pass(
    text, schema_def=None, client=None, model=None, llm_config=None, checker_context=None,
):
    """Extract one bounded text window with error-specific recovery."""
    checker_context = checker_context or {}
    graph_load_kwargs = {
        "external_node_ids": checker_context.get("external_node_ids", []),
        "external_data_type_ids": [
            item["id"] for item in checker_context.get("data_type_nodes", []) if item.get("id")
        ],
        "external_checker_ids_by_key": {
            item["checker_key"]: item["id"]
            for item in checker_context.get("checker_nodes", [])
            if item.get("checker_key") and item.get("id")
        },
    }

    try:
        if model is None:
            _, _, model = get_llm_config(llm_config)
        if client is None:
            client = get_openai_client(llm_config)
        try:
            request_kwargs = {"checker_context": checker_context} if checker_context else {}
            content = request_graph_extraction(client, model, text, schema_def, **request_kwargs)
            return load_graph_json(content, **graph_load_kwargs)
        except JsonParseError as parse_error:
            print(f"LLM extraction repairing JSON: {parse_error}")
            repaired = request_json_repair(client, model, parse_error.content, str(parse_error))
            return load_graph_json(repaired, **graph_load_kwargs)
        except GraphValidationError as validation_error:
            if validation_error.code == "missing_edge_node":
                print(f"LLM extraction dropping invalid edges: {validation_error}")
                return load_graph_json(content, drop_invalid_edges=True, **graph_load_kwargs)
            print(f"LLM extraction retrying with validation guidance: {validation_error}")
            repaired_content = request_graph_extraction(
                client,
                model,
                text,
                schema_def,
                repair_instruction=(
                    f"上一次返回校验失败：{validation_error}。"
                    "请重新抽取，并确保所有节点字段完整、properties 为对象、"
                    "每条关系的 source/target 都在 nodes 中声明。"
                ),
                **({"checker_context": checker_context} if checker_context else {}),
            )
            return load_graph_json(repaired_content, **graph_load_kwargs)
        except LLMTruncatedError:
            raise
    except LLMTruncatedError:
        raise
    except Exception as e:
        print(f"LLM extraction error: {e}")
        traceback.print_exc()
        raise RuntimeError(f"AI 抽取失败：{e}") from e


def extract_entities_with_llm(text, schema_def=None, llm_config=None, checker_context=None):
    """Use LLM to extract entities and relationships from text."""
    chunk_chars = int(os.getenv("LLM_CHUNK_CHARS", "1200"))
    overlap_chars = int(os.getenv("LLM_CHUNK_OVERLAP_CHARS", "120"))
    max_chunks = int(os.getenv("LLM_MAX_CHUNKS", "48"))
    chunk_concurrency = int(os.getenv("LLM_CHUNK_CONCURRENCY", "3"))

    chunks = split_text_chunks(
        text,
        chunk_chars=chunk_chars,
        overlap_chars=overlap_chars,
        max_chunks=max_chunks,
    )
    _, _, model = get_llm_config(llm_config)
    chunk_concurrency = max(1, min(chunk_concurrency, len(chunks)))
    request_slots = threading.BoundedSemaphore(chunk_concurrency)

    def run_single(chunk_text):
        with request_slots:
            return extract_entities_single_pass(
                chunk_text,
                schema_def,
                None,
                model,
                llm_config=llm_config,
                checker_context=checker_context,
            )

    def extract_chunk(idx, chunk):
        chunk_text = f"[文档分块 {idx}/{len(chunks)}]\n{chunk}"
        try:
            return idx, run_single(chunk_text)
        except LLMTruncatedError as truncated_error:
            child_texts = split_truncated_text(chunk, overlap_chars)
            print(
                f"LLM extraction chunk {idx}/{len(chunks)} truncated; "
                f"retrying once with child sizes {[len(item) for item in child_texts]} "
                f"(partial_chars={len(truncated_error.partial_content)})"
            )

            def extract_child(child_idx, child_text):
                labeled_text = (
                    f"[文档分块 {idx}/{len(chunks)}，截断兜底 {child_idx}/2]\n{child_text}"
                )
                try:
                    return run_single(labeled_text)
                except LLMTruncatedError as child_error:
                    print(
                        f"LLM extraction child {idx}.{child_idx} still truncated; "
                        f"skipping original chunk (partial_chars={len(child_error.partial_content)})"
                    )
                    return None

            with ThreadPoolExecutor(max_workers=2) as fallback_executor:
                child_graphs = list(fallback_executor.map(
                    lambda item: extract_child(*item),
                    enumerate(child_texts, start=1),
                ))
            if any(graph is None for graph in child_graphs):
                return idx, None
            return idx, merge_graph_data(
                child_graphs, (checker_context or {}).get("external_node_ids", [])
            )
        except Exception as e:
            raise RuntimeError(f"分块 {idx}/{len(chunks)} 抽取失败：{e}") from e

    graphs_by_idx = {}
    with ThreadPoolExecutor(max_workers=chunk_concurrency) as executor:
        futures = [
            executor.submit(extract_chunk, idx, chunk)
            for idx, chunk in enumerate(chunks, start=1)
        ]
        for future in as_completed(futures):
            idx, graph = future.result()
            graphs_by_idx[idx] = graph

    graphs = [
        graphs_by_idx[idx] for idx in sorted(graphs_by_idx)
        if graphs_by_idx[idx] is not None
    ]
    if not graphs:
        raise RuntimeError("AI 抽取失败：所有文档分块的输出均被截断")
    external_ids = (checker_context or {}).get("external_node_ids", [])
    combined_graph = graphs[0] if len(graphs) == 1 else merge_graph_data(graphs, external_ids)
    graph = remap_graph_node_ids(combined_graph, external_ids)
    return finalize_extracted_signal_routes(graph, checker_context)


# ── Neo4j Graph Operations ─────────────────────────────
def clear_project_graph(project_id):
    """Remove all nodes/edges for a project."""
    run_cypher(
        "MATCH (n {project_id: $pid}) DETACH DELETE n",
        {"pid": project_id}
    )


def insert_graph_data(project_id, graph_data):
    """Insert nodes and edges into Neo4j."""
    nodes = graph_data.get("nodes", [])
    edges = graph_data.get("edges", [])

    for node in nodes:
        props = node.get("properties", {})
        props["project_id"] = project_id
        props["node_id"] = node["id"]
        props["name"] = node.get("name", node["id"])
        label = node.get("label", "Entity").replace(" ", "_")
        # Sanitize label
        label = "".join(c for c in label if c.isalnum() or c == "_") or "Entity"
        query = f"MERGE (n:`{label}` {{node_id: $node_id, project_id: $project_id}}) SET n += $props"
        run_cypher(query, {"node_id": node["id"], "project_id": project_id, "props": props})

    for edge in edges:
        rel_type = edge.get("type", "RELATED_TO").replace(" ", "_")
        rel_type = "".join(c for c in rel_type if c.isalnum() or c == "_") or "RELATED_TO"
        props = edge.get("properties", {})
        props["project_id"] = project_id
        query = f"""
            MATCH (a {{node_id: $source, project_id: $pid}})
            MATCH (b {{node_id: $target, project_id: $pid}})
            MERGE (a)-[r:`{rel_type}` {{project_id: $pid}}]->(b)
            SET r += $props
        """
        run_cypher(query, {
            "source": edge["source"],
            "target": edge["target"],
            "pid": project_id,
            "props": props,
        })

    return len(nodes), len(edges)


def merge_project_graph(project_id):
    """Merge duplicate nodes in an existing project graph and rewrite the graph."""
    current_graph = get_graph_data(project_id)
    before_node_count = len(current_graph.get("nodes", []))
    before_edge_count = len(current_graph.get("edges", []))
    merged_graph = merge_graph_data([current_graph])
    after_node_count = len(merged_graph.get("nodes", []))
    after_edge_count = len(merged_graph.get("edges", []))

    clear_project_graph(project_id)
    insert_graph_data(project_id, merged_graph)

    return {
        "before_node_count": before_node_count,
        "after_node_count": after_node_count,
        "merged_node_count": before_node_count - after_node_count,
        "before_edge_count": before_edge_count,
        "after_edge_count": after_edge_count,
        "removed_edge_count": before_edge_count - after_edge_count,
        "status": "merged",
    }


def preview_project_graph_merge_with_llm(project_id, llm_config=None):
    """Return validated LLM suggestions for review without changing Neo4j."""
    current_graph = get_graph_data(project_id)
    before_node_count = len(current_graph.get("nodes", []))
    before_edge_count = len(current_graph.get("edges", []))
    _, _, model = get_llm_config(llm_config)
    client = get_openai_client(llm_config)

    try:
        content = request_llm_node_merge_groups(client, model, current_graph)
        groups, skipped_groups = load_llm_merge_groups(content, current_graph)
    except Exception as e:
        print(f"LLM node merge error: {e}")
        traceback.print_exc()
        raise RuntimeError(f"AI 节点融合失败：{e}") from e

    node_by_id = {node["id"]: node for node in current_graph.get("nodes", [])}
    review_id = str(uuid.uuid4())
    review_groups = [
        {
            "node_ids": group["node_ids"],
            "reason": group.get("reason", ""),
            "nodes": [
                {"id": node_id, "label": node_by_id[node_id].get("label", "Entity"),
                 "name": node_by_id[node_id].get("name", node_id),
                 "is_checker": is_checker_node(node_by_id[node_id]),
                 "accepted_signals": (node_by_id[node_id].get("properties") or {}).get("accepted_signals"),
                 "accepted_signals_reason": (node_by_id[node_id].get("properties") or {}).get("accepted_signals_reason", ""),
                 "accepted_signals_uncertainty": (node_by_id[node_id].get("properties") or {}).get("accepted_signals_uncertainty", "")}
                for node_id in group["node_ids"]
            ],
        }
        for group in groups
    ]
    db = get_db()
    db.execute(
        "INSERT INTO merge_reviews (id, project_id, groups_json, status, created_at) VALUES (?,?,?,?,?)",
        (review_id, project_id, json.dumps(groups, ensure_ascii=False), "pending", datetime.utcnow().isoformat()),
    )
    db.commit()
    db.close()

    return {
        "review_id": review_id,
        "before_node_count": before_node_count,
        "before_edge_count": before_edge_count,
        "groups": review_groups,
        "suggested_group_count": len(groups),
        "skipped_group_count": len(skipped_groups),
        "skipped_groups": skipped_groups,
        "status": "awaiting_review",
    }


def confirm_project_graph_merge(project_id, review_id, requested_groups):
    """Validate a reviewed subset against both the preview and current project graph."""
    db = get_db()
    review = db.execute(
        "SELECT groups_json, status FROM merge_reviews WHERE id=? AND project_id=?",
        (review_id, project_id),
    ).fetchone()
    if not review:
        db.close()
        raise LookupError("合并审核记录不存在")
    if review["status"] != "pending":
        db.close()
        raise RuntimeError("该合并审核结果已确认或当前不可确认")
    original_groups = json.loads(review["groups_json"])

    if not isinstance(requested_groups, list):
        db.close()
        raise GraphValidationError("invalid_merge_groups", "groups 必须是数组")
    allowed_groups = [set(group["node_ids"]) for group in original_groups]
    sanitized = []
    for raw_group in requested_groups:
        if not isinstance(raw_group, dict) or not isinstance(raw_group.get("node_ids"), list):
            db.close()
            raise GraphValidationError("invalid_merge_group", "每个合并组必须包含 node_ids 数组")
        node_ids = list(dict.fromkeys(str(node_id) for node_id in raw_group["node_ids"]))
        if len(node_ids) < 2:
            db.close()
            raise GraphValidationError("invalid_merge_group", "每个合并组至少需要 2 个节点")
        matches = [idx for idx, allowed in enumerate(allowed_groups) if set(node_ids) <= allowed]
        if len(matches) != 1:
            db.close()
            raise GraphValidationError("tampered_merge_group", "合并组不是原始审核建议的有效子集")
        original = original_groups[matches[0]]
        sanitized.append({"node_ids": node_ids, "reason": original.get("reason", "")})

    current_graph = get_graph_data(project_id)
    # Re-run all safety checks against current project data, including existence,
    # same-label enforcement, and duplicate membership across groups.
    validated, skipped = load_llm_merge_groups(
        json.dumps({"groups": sanitized}, ensure_ascii=False), current_graph
    )
    if skipped or len(validated) != len(sanitized):
        db.close()
        detail = skipped[0]["reason"] if skipped else "审核数据无效"
        raise GraphValidationError("unsafe_merge_groups", f"确认阶段安全校验失败：{detail}")

    claimed = db.execute(
        "UPDATE merge_reviews SET status='processing' WHERE id=? AND project_id=? AND status='pending'",
        (review_id, project_id),
    ).rowcount
    db.commit()
    db.close()
    if claimed != 1:
        raise RuntimeError("该合并审核结果已确认或当前不可确认")

    before_node_count = len(current_graph.get("nodes", []))
    before_edge_count = len(current_graph.get("edges", []))
    merged_graph = merge_graph_data_with_groups(current_graph, validated)
    try:
        if validated:
            clear_project_graph(project_id)
            insert_graph_data(project_id, merged_graph)
    except Exception:
        db = get_db()
        db.execute("UPDATE merge_reviews SET status='pending' WHERE id=? AND status='processing'", (review_id,))
        db.commit()
        db.close()
        raise

    db = get_db()
    db.execute(
        "UPDATE merge_reviews SET status='confirmed', confirmed_at=? WHERE id=? AND status='processing'",
        (datetime.utcnow().isoformat(), review_id),
    )
    db.commit()
    db.close()
    after_node_count = len(merged_graph.get("nodes", []))
    after_edge_count = len(merged_graph.get("edges", []))
    return {
        "review_id": review_id, "before_node_count": before_node_count,
        "after_node_count": after_node_count, "merged_node_count": before_node_count - after_node_count,
        "before_edge_count": before_edge_count, "after_edge_count": after_edge_count,
        "removed_edge_count": before_edge_count - after_edge_count,
        "merged_group_count": len(validated), "status": "merged",
    }


def get_graph_data(project_id):
    """Retrieve all nodes and edges for a project from Neo4j."""
    # Get nodes
    node_records = run_cypher(
        "MATCH (n {project_id: $pid}) RETURN n, labels(n) as labels",
        {"pid": project_id}
    )
    nodes = []
    node_ids = set()
    for rec in node_records:
        n = dict(rec["n"])
        labels = rec["labels"]
        node_id = n.get("node_id", str(uuid.uuid4()))
        if node_id in node_ids:
            continue
        node_ids.add(node_id)
        label = labels[0] if labels else "Entity"
        nodes.append({
            "id": node_id,
            "name": n.get("name", node_id),
            "label": label,
            "properties": {k: v for k, v in n.items() if k not in ("node_id", "project_id", "name")}
        })

    # Get edges
    edge_records = run_cypher(
        """MATCH (a {project_id: $pid})-[r]->(b {project_id: $pid})
           RETURN a.node_id as source, b.node_id as target, type(r) as rel_type, properties(r) as props""",
        {"pid": project_id}
    )
    edges = []
    for rec in edge_records:
        props = rec.get("props", {})
        if props:
            props = {k: v for k, v in props.items() if k != "project_id"}
        edges.append({
            "source": rec["source"],
            "target": rec["target"],
            "type": rec["rel_type"],
            "properties": props,
        })

    return {"nodes": nodes, "edges": edges}


def ensure_project_exists(project_id):
    db = get_db()
    exists = db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone()
    db.close()
    if not exists:
        raise LookupError("Project not found")


def graph_counts(project_id):
    data = get_graph_data(project_id)
    return {"node_count": len(data["nodes"]), "edge_count": len(data["edges"])}


def create_graph_node(project_id, payload):
    ensure_project_exists(project_id)
    name = str(payload.get("name", "")).strip()
    if not name:
        raise GraphValidationError("missing_node_fields", "节点 name 不能为空")
    label = sanitize_graph_identifier(payload.get("label"), "label")
    properties = validate_editable_properties(
        payload.get("properties", {}), {"project_id", "node_id", "name"}
    )
    node_id = generate_node_id()
    stored = {**properties, "project_id": project_id, "node_id": node_id, "name": name}
    run_cypher(
        f"CREATE (n:`{label}`) SET n = $properties",
        {"properties": stored},
    )
    return {"node": {"id": node_id, "name": name, "label": label, "properties": properties}, **graph_counts(project_id)}


def update_graph_node(project_id, node_id, payload):
    ensure_project_exists(project_id)
    if "id" in payload and str(payload["id"]).strip() != node_id:
        raise GraphValidationError("immutable_node_id", "节点 ID 创建后不可修改")
    name = str(payload.get("name", "")).strip()
    if not name:
        raise GraphValidationError("missing_node_name", "节点 name 不能为空")
    label = sanitize_graph_identifier(payload.get("label"), "label")
    properties = validate_editable_properties(
        payload.get("properties", {}), {"project_id", "node_id", "name"}
    )
    records = run_cypher(
        "MATCH (n {project_id: $pid, node_id: $node_id}) RETURN labels(n) AS labels",
        {"pid": project_id, "node_id": node_id},
    )
    if not records:
        raise LookupError("节点不存在")
    old_labels = [sanitize_graph_identifier(item, "label") for item in records[0]["labels"]]
    remove_clause = " ".join(f"REMOVE n:`{old}`" for old in old_labels if old != label)
    stored = {**properties, "project_id": project_id, "node_id": node_id, "name": name}
    run_cypher(
        f"MATCH (n {{project_id: $pid, node_id: $node_id}}) SET n = $properties SET n:`{label}` {remove_clause}",
        {"pid": project_id, "node_id": node_id, "properties": stored},
    )
    return {"node": {"id": node_id, "name": name, "label": label, "properties": properties}, **graph_counts(project_id)}


def delete_graph_node(project_id, node_id):
    ensure_project_exists(project_id)
    records = run_cypher(
        "MATCH (n {project_id: $pid, node_id: $node_id}) "
        "OPTIONAL MATCH (n)-[r]-() RETURN n IS NOT NULL AS exists, count(r) AS relationship_count",
        {"pid": project_id, "node_id": node_id},
    )
    if not records or not records[0]["exists"]:
        raise LookupError("节点不存在")
    relationship_count = records[0]["relationship_count"]
    run_cypher(
        "MATCH (n {project_id: $pid, node_id: $node_id}) DETACH DELETE n",
        {"pid": project_id, "node_id": node_id},
    )
    return {"deleted_node_id": node_id, "deleted_relationship_count": relationship_count, **graph_counts(project_id)}


def validate_relationship_identity(identity, prefix=""):
    if not isinstance(identity, dict):
        raise GraphValidationError("invalid_relationship", f"{prefix or 'relationship'} 必须是对象")
    source = str(identity.get("source", "")).strip()
    target = str(identity.get("target", "")).strip()
    rel_type = sanitize_graph_identifier(identity.get("type"), f"{prefix}type".strip())
    if not source or not target:
        raise GraphValidationError("missing_relationship_nodes", "关系 source 和 target 不能为空")
    return source, target, rel_type


def ensure_relationship_nodes(project_id, source, target):
    records = run_cypher(
        "MATCH (n {project_id: $pid}) WHERE n.node_id IN [$source, $target] "
        "RETURN collect(DISTINCT n.node_id) AS ids",
        {"pid": project_id, "source": source, "target": target},
    )
    found = set(records[0]["ids"] if records else [])
    missing = [node_id for node_id in (source, target) if node_id not in found]
    if missing:
        raise GraphValidationError("missing_relationship_node", f"关系节点不存在：{', '.join(missing)}")


def relationship_exists(project_id, source, target, rel_type):
    records = run_cypher(
        f"MATCH (a {{project_id: $pid, node_id: $source}})-[r:`{rel_type}` {{project_id: $pid}}]->"
        "(b {project_id: $pid, node_id: $target}) RETURN count(r) AS count",
        {"pid": project_id, "source": source, "target": target},
    )
    return bool(records[0]["count"])


def create_graph_relationship(project_id, payload):
    ensure_project_exists(project_id)
    source, target, rel_type = validate_relationship_identity(payload)
    properties = validate_editable_properties(payload.get("properties", {}), {"project_id"})
    ensure_relationship_nodes(project_id, source, target)
    if relationship_exists(project_id, source, target, rel_type):
        raise FileExistsError("相同起点、终点和类型的关系已存在")
    run_cypher(
        f"MATCH (a {{project_id: $pid, node_id: $source}}), (b {{project_id: $pid, node_id: $target}}) "
        f"CREATE (a)-[r:`{rel_type}`]->(b) SET r = $properties",
        {"pid": project_id, "source": source, "target": target,
         "properties": {**properties, "project_id": project_id}},
    )
    return {"relationship": {"source": source, "target": target, "type": rel_type, "properties": properties}, **graph_counts(project_id)}


def update_graph_relationship(project_id, payload):
    ensure_project_exists(project_id)
    old_source, old_target, old_type = validate_relationship_identity(payload.get("original"), "original ")
    relationship = payload.get("relationship")
    new_source, new_target, new_type = validate_relationship_identity(relationship, "relationship ")
    properties = validate_editable_properties(relationship.get("properties", {}), {"project_id"})
    if not relationship_exists(project_id, old_source, old_target, old_type):
        raise LookupError("关系不存在")
    ensure_relationship_nodes(project_id, new_source, new_target)
    changed_identity = (old_source, old_target, old_type) != (new_source, new_target, new_type)
    if changed_identity and relationship_exists(project_id, new_source, new_target, new_type):
        raise FileExistsError("目标关系已存在")
    run_cypher(
        f"MATCH (old_source {{project_id: $pid, node_id: $old_source}})-[old:`{old_type}` {{project_id: $pid}}]->"
        "(old_target {project_id: $pid, node_id: $old_target}) "
        "MATCH (new_source {project_id: $pid, node_id: $new_source}), "
        "(new_target {project_id: $pid, node_id: $new_target}) "
        f"DELETE old CREATE (new_source)-[r:`{new_type}`]->(new_target) SET r = $properties",
        {"pid": project_id, "old_source": old_source, "old_target": old_target,
         "new_source": new_source, "new_target": new_target,
         "properties": {**properties, "project_id": project_id}},
    )
    return {"relationship": {"source": new_source, "target": new_target, "type": new_type, "properties": properties}, **graph_counts(project_id)}


def delete_graph_relationship(project_id, payload):
    ensure_project_exists(project_id)
    source, target, rel_type = validate_relationship_identity(payload)
    if not relationship_exists(project_id, source, target, rel_type):
        raise LookupError("关系不存在")
    run_cypher(
        f"MATCH (a {{project_id: $pid, node_id: $source}})-[r:`{rel_type}` {{project_id: $pid}}]->"
        "(b {project_id: $pid, node_id: $target}) DELETE r",
        {"pid": project_id, "source": source, "target": target},
    )
    return {"deleted_relationship": {"source": source, "target": target, "type": rel_type}, **graph_counts(project_id)}


# ── API Routes ──────────────────────────────────────────

@app.route("/api/health", methods=["GET"])
def health():
    try:
        run_cypher("RETURN 1")
        neo4j_ok = True
    except Exception:
        neo4j_ok = False
    status_code = 200 if neo4j_ok else 503
    return jsonify({"status": "ok" if neo4j_ok else "degraded", "neo4j": neo4j_ok}), status_code


# ─ Projects ─
@app.route("/api/projects", methods=["GET"])
def list_projects():
    db = get_db()
    rows = db.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/projects", methods=["POST"])
def create_project():
    data = request.json
    pid = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    try:
        signal_code_path = project_signal_path_or_default(pid, data.get("signal_code_path", ""))
    except GraphValidationError as exc:
        return jsonify({"error": str(exc), "code": exc.code}), 400
    db = get_db()
    db.execute(
        "INSERT INTO projects "
        "(id, name, description, schema_def, signal_code_path, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (pid, data.get("name", "未命名项目"), data.get("description", ""),
         data.get("schema_def", ""), signal_code_path, now, now)
    )
    db.commit()
    db.close()
    return jsonify({"id": pid, "name": data.get("name"), "created_at": now})


@app.route("/api/projects/<pid>", methods=["GET"])
def get_project(pid):
    db = get_db()
    row = db.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    db.close()
    if not row:
        return jsonify({"error": "Project not found"}), 404
    return jsonify(dict(row))


@app.route("/api/projects/<pid>", methods=["PUT"])
def update_project(pid):
    data = request.json
    now = datetime.utcnow().isoformat()
    try:
        signal_code_path = project_signal_path_or_default(
            pid, data.get("signal_code_path", "")
        )
    except GraphValidationError as exc:
        return jsonify({"error": str(exc), "code": exc.code}), 400
    db = get_db()
    db.execute(
        "UPDATE projects SET name=?, description=?, schema_def=?, signal_code_path=?, updated_at=? WHERE id=?",
        (data.get("name"), data.get("description", ""), data.get("schema_def", ""),
         signal_code_path, now, pid)
    )
    db.commit()
    db.close()
    return jsonify({"status": "updated", "signal_code_path": signal_code_path})


@app.route("/api/projects/<pid>/signal-source-files", methods=["GET"])
def get_signal_source_files(pid):
    try:
        ensure_project_exists(pid)
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    current_path = project_signal_code_path(pid)
    return jsonify({
        "root_label": "SIGNAL_SOURCE_ROOT",
        "current_path": current_path,
        "files": list_signal_source_files(),
    })


@app.route("/api/projects/<pid>/checker-todos", methods=["GET"])
def get_checker_todos(pid):
    try:
        ensure_project_exists(pid)
        return jsonify({"todos": list_checker_todos(pid)})
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404


@app.route("/api/projects/<pid>/checker-todos/<todo_id>", methods=["DELETE"])
def remove_checker_todo(pid, todo_id):
    try:
        ensure_project_exists(pid)
        delete_checker_todo(pid, todo_id)
        return jsonify({"status": "deleted", "todo_id": todo_id})
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404


@app.route("/api/projects/<pid>", methods=["DELETE"])
def delete_project(pid):
    clear_project_graph(pid)
    db = get_db()
    db.execute("DELETE FROM checker_todos WHERE project_id=?", (pid,))
    db.execute("DELETE FROM upload_history WHERE project_id=?", (pid,))
    db.execute("DELETE FROM projects WHERE id=?", (pid,))
    db.commit()
    db.close()
    return jsonify({"status": "deleted"})


# ─ Upload & Extract ─
@app.route("/api/projects/<pid>/upload", methods=["POST"])
def upload_file(pid):
    """Upload a file and return LLM-extracted graph data for human review."""
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    f = request.files["file"]
    schema_def = request.form.get("schema_def", "")
    llm_config = {
        key: value.strip()
        for key, value in {
            "api_key": request.form.get("llm_api_key", ""),
            "base_url": request.form.get("llm_base_url", ""),
            "model": request.form.get("llm_model", ""),
        }.items()
        if value and value.strip()
    }

    # If no schema_def in form, try to get from project
    if not schema_def:
        db = get_db()
        row = db.execute("SELECT schema_def FROM projects WHERE id=?", (pid,)).fetchone()
        db.close()
        if row and row["schema_def"]:
            schema_def = row["schema_def"]

    filename = f.filename
    ext = os.path.splitext(filename)[1].lower()
    save_name = f"{uuid.uuid4()}{ext}"
    save_path = os.path.join(UPLOAD_DIR, save_name)
    f.save(save_path)

    # Record upload
    uid = str(uuid.uuid4())
    now = datetime.utcnow().isoformat()
    db = get_db()
    db.execute(
        "INSERT INTO upload_history (id, project_id, filename, file_type, status, created_at) VALUES (?,?,?,?,?,?)",
        (uid, pid, filename, ext, "processing", now)
    )
    db.commit()
    db.close()

    try:
        # Parse file
        text = parse_file(save_path)
        if not text.strip():
            raise ValueError("File content is empty")

        # Extract with LLM
        checker_context = build_project_checker_context(get_graph_data(pid))
        graph_data = extract_entities_with_llm(
            text, schema_def, llm_config or None, checker_context=checker_context,
        )
        add_adapter_previews(pid, graph_data)
        checker_todo_count = save_checker_todos(pid, uid, graph_data)

        # Do not write to Neo4j until the user has reviewed the candidates.
        node_count = len(graph_data.get("nodes", []))
        edge_count = len(graph_data.get("edges", []))
        db = get_db()
        db.execute(
            "UPDATE upload_history SET status='awaiting_review', node_count=?, edge_count=? WHERE id=?",
            (node_count, edge_count, uid)
        )
        db.commit()
        db.close()

        return jsonify({
            "upload_id": uid,
            "filename": filename,
            "node_count": node_count,
            "edge_count": edge_count,
            "status": "awaiting_review",
            "graph_data": graph_data,
            "checker_todo_count": checker_todo_count,
        })
    except Exception as e:
        traceback.print_exc()
        db = get_db()
        db.execute("UPDATE upload_history SET status='error' WHERE id=?", (uid,))
        db.commit()
        db.close()
        return jsonify({"error": str(e)}), 500


@app.route("/api/projects/<pid>/uploads/<uid>/confirm", methods=["POST"])
def confirm_upload(pid, uid):
    """Validate and insert the subset of LLM candidates approved by a user."""
    db = get_db()
    upload = db.execute(
        "SELECT id, status FROM upload_history WHERE id=? AND project_id=?",
        (uid, pid),
    ).fetchone()
    db.close()
    if not upload:
        return jsonify({"error": "Upload not found"}), 404
    if upload["status"] != "awaiting_review":
        return jsonify({"error": "该上传记录已审核或当前不可审核"}), 409

    try:
        payload = request.get_json(silent=True) or {}
        checker_context = build_project_checker_context(get_graph_data(pid))
        graph_data = normalize_graph_data(
            payload.get("graph_data"), validate_checker_candidates=True,
            external_node_ids=checker_context["external_node_ids"],
            external_checker_keys={
                item["checker_key"] for item in checker_context["checker_nodes"]
                if item.get("checker_key")
            },
        )
        node_count, edge_count = insert_graph_data(pid, graph_data)
        adapter_results = write_confirmed_adapters(pid, graph_data)
        delete_confirmed_checker_todos(pid, uid, graph_data)

        db = get_db()
        db.execute(
            "UPDATE upload_history SET status='done', node_count=?, edge_count=? WHERE id=? AND project_id=?",
            (node_count, edge_count, uid, pid),
        )
        db.commit()
        db.close()
        return jsonify({
            "upload_id": uid,
            "node_count": node_count,
            "edge_count": edge_count,
            "status": "done",
            "adapter_results": adapter_results,
        })
    except GraphValidationError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/projects/<pid>/uploads", methods=["GET"])
def list_uploads(pid):
    db = get_db()
    rows = db.execute(
        "SELECT * FROM upload_history WHERE project_id=? ORDER BY created_at DESC", (pid,)
    ).fetchall()
    db.close()
    return jsonify([dict(r) for r in rows])


# ─ Graph Data ─
@app.route("/api/projects/<pid>/graph", methods=["GET"])
def get_project_graph(pid):
    """Get graph data for rendering."""
    data = get_graph_data(pid)
    return jsonify(data)


def graph_crud_response(operation):
    try:
        return jsonify(operation())
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except FileExistsError as e:
        return jsonify({"error": str(e)}), 409
    except GraphValidationError as e:
        return jsonify({"error": str(e), "code": e.code}), 400
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/projects/<pid>/graph/nodes", methods=["POST"])
def create_project_graph_node(pid):
    payload = request.get_json(silent=True) or {}
    return graph_crud_response(lambda: create_graph_node(pid, payload))


@app.route("/api/projects/<pid>/graph/nodes/<path:node_id>", methods=["PUT"])
def update_project_graph_node(pid, node_id):
    payload = request.get_json(silent=True) or {}
    return graph_crud_response(lambda: update_graph_node(pid, node_id, payload))


@app.route("/api/projects/<pid>/graph/nodes/<path:node_id>", methods=["DELETE"])
def delete_project_graph_node(pid, node_id):
    return graph_crud_response(lambda: delete_graph_node(pid, node_id))


@app.route("/api/projects/<pid>/graph/relationships", methods=["POST"])
def create_project_graph_relationship(pid):
    payload = request.get_json(silent=True) or {}
    return graph_crud_response(lambda: create_graph_relationship(pid, payload))


@app.route("/api/projects/<pid>/graph/relationships", methods=["PUT"])
def update_project_graph_relationship(pid):
    payload = request.get_json(silent=True) or {}
    return graph_crud_response(lambda: update_graph_relationship(pid, payload))


@app.route("/api/projects/<pid>/graph/relationships", methods=["DELETE"])
def delete_project_graph_relationship(pid):
    payload = request.get_json(silent=True) or {}
    return graph_crud_response(lambda: delete_graph_relationship(pid, payload))


@app.route("/api/projects/<pid>/graph/clear", methods=["POST"])
def clear_graph(pid):
    clear_project_graph(pid)
    return jsonify({"status": "cleared"})


@app.route("/api/projects/<pid>/graph/merge", methods=["POST"])
def merge_graph(pid):
    """Merge duplicate nodes in the current project graph."""
    return jsonify(merge_project_graph(pid))


@app.route("/api/projects/<pid>/graph/merge/llm/preview", methods=["POST"])
def preview_graph_merge_with_llm(pid):
    """Ask the LLM for duplicate-node suggestions without changing the graph."""
    payload = request.get_json(silent=True) or {}
    llm_config = {
        key: str(value).strip()
        for key, value in {
            "api_key": payload.get("llm_api_key", payload.get("api_key", "")),
            "base_url": payload.get("llm_base_url", payload.get("base_url", "")),
            "model": payload.get("llm_model", payload.get("model", "")),
        }.items()
        if value and str(value).strip()
    }
    try:
        return jsonify(preview_project_graph_merge_with_llm(pid, llm_config or None))
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/projects/<pid>/graph/merge/llm/<review_id>/confirm", methods=["POST"])
def confirm_graph_merge_with_llm(pid, review_id):
    """Execute the reviewed subset of a one-time merge preview."""
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify(confirm_project_graph_merge(pid, review_id, payload.get("groups")))
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 409
    except GraphValidationError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/demo/welding", methods=["POST"])
def init_welding_demo():
    """Create the built-in welding project and load its offline demo graph."""
    pid = ensure_demo_project()
    clear_project_graph(pid)
    node_count, edge_count = insert_graph_data(pid, remap_graph_node_ids(WELDING_DEMO_GRAPH))
    return jsonify({
        "project_id": pid,
        "node_count": node_count,
        "edge_count": edge_count,
        "status": "ready",
    })


@app.route("/api/demo/interactive", methods=["POST"])
def init_interactive_demo():
    """Create the typed-signal checker demo and reset its live window."""
    try:
        pid = ensure_interactive_demo_project()
        clear_project_graph(pid)
        node_count, edge_count = insert_graph_data(pid, INTERACTIVE_DEMO_GRAPH)
        runtime.reset()
        return jsonify({"project_id": pid, "node_count": node_count, "edge_count": edge_count,
                        "samples": INTERACTIVE_SAMPLES})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/demo/interactive/catalog", methods=["GET"])
def get_interactive_catalog():
    return jsonify({"checkers": checker_catalog(), "signals": signal_catalog(),
                    "signal_details": signal_catalog_details(), "samples": INTERACTIVE_SAMPLES})


@app.route("/api/demo/interactive/run", methods=["POST"])
def run_interactive_demo():
    payload = request.get_json(silent=True) or {}
    run_id = str(payload.get("run_id") or "").strip()
    if not run_id:
        return jsonify({"error": "run_id 不能为空"}), 400
    try:
        ensure_project_exists(INTERACTIVE_DEMO_PROJECT_ID)
        graph = get_graph_data(INTERACTIVE_DEMO_PROJECT_ID)
        return jsonify(runtime.execute(run_id, payload.get("input", {}), graph))
    except (ValueError, GraphValidationError) as e:
        return jsonify({"error": str(e)}), 400
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/demo/interactive/state", methods=["GET"])
def get_interactive_state():
    return jsonify(runtime.current())


@app.route("/api/demo/interactive/reset", methods=["POST"])
def reset_interactive_state():
    payload = request.get_json(silent=True) or {}
    return jsonify(runtime.reset(payload.get("run_id")))


@app.route("/api/projects/<pid>/checker/catalog", methods=["GET"])
def get_project_checker_catalog(pid):
    try:
        ensure_project_exists(pid)
        samples = INTERACTIVE_SAMPLES if pid == INTERACTIVE_DEMO_PROJECT_ID else []
        return jsonify({"checkers": checker_catalog(), "signals": signal_catalog(),
                        "signal_details": signal_catalog_details(), "samples": samples})
    except LookupError as e:
        return jsonify({"error": str(e)}), 404


@app.route("/api/projects/<pid>/checker/run", methods=["POST"])
def run_project_checkers(pid):
    payload = request.get_json(silent=True) or {}
    run_id = str(payload.get("run_id") or "").strip()
    if not run_id:
        return jsonify({"error": "run_id 不能为空"}), 400
    try:
        ensure_project_exists(pid)
        graph = get_graph_data(pid)
        return jsonify(project_runtime(pid).execute(run_id, payload.get("input", {}), graph))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except LookupError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/projects/<pid>/checker/state", methods=["GET"])
def get_project_checker_state(pid):
    try:
        ensure_project_exists(pid)
        return jsonify(project_runtime(pid).current())
    except LookupError as e:
        return jsonify({"error": str(e)}), 404


@app.route("/api/projects/<pid>/checker/reset", methods=["POST"])
def reset_project_checker_state(pid):
    payload = request.get_json(silent=True) or {}
    try:
        ensure_project_exists(pid)
        return jsonify(project_runtime(pid).reset(payload.get("run_id")))
    except LookupError as e:
        return jsonify({"error": str(e)}), 404


# ── Diagnostic MVP ─────────────────────────────────────
def diagnosis_error_response(exc, status=400):
    body = {"error": {"code": exc.code, "message": str(exc)}}
    if exc.field_name:
        body["error"]["field"] = exc.field_name
    return jsonify(body), status


@app.route("/api/diagnosis/capabilities", methods=["GET"])
def get_diagnosis_capabilities():
    aliases = {}
    for alias, code in CATEGORY_ALIASES.items():
        aliases.setdefault(code, []).append(alias)
    return jsonify({
        "schema_version": "diagnostic-mvp.v1",
        "diagnosable_categories": sorted(DIAGNOSABLE_CATEGORIES),
        "category_aliases": aliases,
        "default_policy": diagnosis_sessions.default_policy.__dict__,
        "event_aggregation": {
            "counting_mode": "any_consecutive_diagnosable_anomaly",
            "category_selection": "highest_mean_class_score_in_trigger_window",
            "low_confidence_margin": 0.10,
        },
        "state_storage": "single_process_memory",
        "accepted_classifier_format": "multimodal-welding-interface.v2 prediction JSON",
        "detection_methods": DETECTION_METHODS,
        "model_adapter": model_adapter_status(),
    })


@app.route("/api/diagnosis/model/status", methods=["GET"])
def get_multimodal_model_status():
    status = model_adapter_status()
    return jsonify(status), 200 if status["ready"] else 503


@app.route("/api/projects/<pid>/diagnosis/infer", methods=["POST"])
def infer_multimodal_sample(pid):
    try:
        ensure_project_exists(pid)
        image = request.files.get("image")
        sequence = request.files.get("sequence")
        if image is None or sequence is None:
            raise ModelInferenceError(
                "missing_model_input", "必须同时上传一张图片和一个 Current/Voltage/Sound CSV", 400
            )
        result = run_model_inference(
            image.read(), image.filename,
            sequence.read(), sequence.filename,
        )
        result = select_detection_method(result, request.form.get("detection_method", "fusion"))
        return jsonify(result)
    except ModelInferenceError as exc:
        return jsonify({"error": {"code": exc.code, "message": str(exc)}}), exc.status
    except LookupError as exc:
        return jsonify({"error": {"code": "project_not_found", "message": str(exc)}}), 404


@app.route("/api/projects/<pid>/diagnosis/continuous/prepare", methods=["POST"])
def prepare_continuous_record(pid):
    try:
        ensure_project_exists(pid)
        signals = request.files.get("signals")
        audio = request.files.get("audio")
        if signals is None or audio is None:
            raise ContinuousDataError(
                "missing_continuous_input", "必须同时选择电流电压.npz和音频.wav", 400
            )
        if not str(signals.filename or "").lower().endswith(".npz"):
            raise ContinuousDataError("invalid_npz_type", "signals必须是NPZ文件")
        if not str(audio.filename or "").lower().endswith(".wav"):
            raise ContinuousDataError("invalid_audio_type", "audio必须是WAV文件")
        return jsonify(continuous_records.create(signals.read(), audio.read())), 201
    except ContinuousDataError as exc:
        return jsonify({"error": {"code": exc.code, "message": str(exc)}}), exc.status
    except LookupError as exc:
        return jsonify({"error": {"code": "project_not_found", "message": str(exc)}}), 404


@app.route(
    "/api/projects/<pid>/diagnosis/continuous/<continuous_session_id>/infer",
    methods=["POST"],
)
def infer_continuous_frame(pid, continuous_session_id):
    try:
        ensure_project_exists(pid)
        image = request.files.get("image")
        if image is None:
            raise ContinuousDataError("missing_frame_image", "必须上传当前帧图片", 400)
        try:
            frame_position = int(request.form.get("frame_position", ""))
        except (TypeError, ValueError) as exc:
            raise ContinuousDataError("invalid_frame_position", "frame_position必须是整数") from exc
        frame = continuous_records.get(continuous_session_id).frame_input(frame_position)
        prediction = run_model_inference(
            image.read(), image.filename,
            frame["sequence_bytes"], f"frame_{frame['frame_number']:06d}.csv",
        )
        prediction = select_detection_method(
            prediction, request.form.get("detection_method", "fusion")
        )
        return jsonify({
            "frame_number": frame["frame_number"],
            "frame_time_s": frame["frame_time_s"],
            "waveform": frame["waveform"],
            "prediction": prediction,
        })
    except ContinuousDataError as exc:
        return jsonify({"error": {"code": exc.code, "message": str(exc)}}), exc.status
    except ModelInferenceError as exc:
        return jsonify({"error": {"code": exc.code, "message": str(exc)}}), exc.status
    except LookupError as exc:
        return jsonify({"error": {"code": "project_not_found", "message": str(exc)}}), 404


@app.route(
    "/api/projects/<pid>/diagnosis/continuous/<continuous_session_id>",
    methods=["DELETE"],
)
def close_continuous_record(pid, continuous_session_id):
    try:
        ensure_project_exists(pid)
        if not continuous_records.close(continuous_session_id):
            raise ContinuousDataError("continuous_session_not_found", "连续数据会话不存在", 404)
        return jsonify({"status": "closed"})
    except ContinuousDataError as exc:
        return jsonify({"error": {"code": exc.code, "message": str(exc)}}), exc.status
    except LookupError as exc:
        return jsonify({"error": {"code": "project_not_found", "message": str(exc)}}), 404


@app.route("/api/projects/<pid>/diagnosis/sessions", methods=["POST"])
def create_diagnosis_session(pid):
    payload = request.get_json(silent=True) or {}
    try:
        ensure_project_exists(pid)
        session = diagnosis_sessions.create(
            pid,
            context=payload.get("context"),
            policy=payload.get("policy"),
            session_id=payload.get("session_id"),
        )
        return jsonify(session.snapshot()), 201
    except DiagnosisInputError as exc:
        status = 409 if exc.code == "session_exists" else 400
        return diagnosis_error_response(exc, status)
    except LookupError as exc:
        return jsonify({"error": {"code": "project_not_found", "message": str(exc)}}), 404


@app.route("/api/projects/<pid>/diagnosis/sessions/<session_id>", methods=["GET"])
def get_diagnosis_session(pid, session_id):
    try:
        ensure_project_exists(pid)
        return jsonify(diagnosis_sessions.get(pid, session_id).snapshot())
    except LookupError as exc:
        return jsonify({"error": {"code": "not_found", "message": str(exc)}}), 404


@app.route("/api/projects/<pid>/diagnosis/sessions/<session_id>", methods=["DELETE"])
def close_diagnosis_session(pid, session_id):
    try:
        ensure_project_exists(pid)
        state = diagnosis_sessions.close(pid, session_id)
        return jsonify({"status": "closed", "session": state})
    except LookupError as exc:
        return jsonify({"error": {"code": "not_found", "message": str(exc)}}), 404


@app.route("/api/projects/<pid>/diagnosis/sessions/<session_id>/frames", methods=["POST"])
def submit_diagnosis_frame(pid, session_id):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return diagnosis_error_response(
            DiagnosisInputError("invalid_json", "请求体必须是 JSON 对象")
        )
    try:
        ensure_project_exists(pid)
        session = diagnosis_sessions.get(pid, session_id)
        prediction_payload = payload.get("prediction")
        if prediction_payload is None and ("predicted_label" in payload or "predicted_class" in payload):
            prediction_payload = payload
        classification = normalize_classification(prediction_payload)
        frame_id = payload.get("frame_id") or payload.get("sample_id")
        observation_context = payload.get("context")
        if observation_context is not None and not isinstance(observation_context, dict):
            raise DiagnosisInputError("invalid_context", "context 必须是对象", "context")
        result = session.process(frame_id, classification, observation_context)
        if result["new_event"]:
            graph = get_graph_data(pid)
            diagnosis_context = dict(session.context)
            for key, value in result["new_event"].get("observed_context", {}).items():
                if isinstance(value, dict) and isinstance(diagnosis_context.get(key), dict):
                    diagnosis_context[key] = {**diagnosis_context[key], **value}
                else:
                    diagnosis_context[key] = value
            result["diagnosis"] = diagnose_from_graph(
                graph,
                result["new_event"]["category"],
                diagnosis_context,
                limit=3,
            )
        else:
            result["diagnosis"] = None
        return jsonify(result)
    except DiagnosisInputError as exc:
        return diagnosis_error_response(exc, 422)
    except LookupError as exc:
        return jsonify({"error": {"code": "not_found", "message": str(exc)}}), 404


@app.route("/api/projects/<pid>/demo/merge", methods=["POST"])
def load_merge_demo_into_project(pid):
    """Replace the selected project's graph with a duplicate-node merge demo graph."""
    db = get_db()
    row = db.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        db.close()
        return jsonify({"error": "Project not found"}), 404

    now = datetime.utcnow().isoformat()
    db.execute(
        "UPDATE projects SET schema_def=?, updated_at=? WHERE id=?",
        (WELDING_SCHEMA_DEF, now, pid),
    )
    db.commit()
    db.close()

    clear_project_graph(pid)
    node_count, edge_count = insert_graph_data(pid, remap_graph_node_ids(WELDING_MERGE_DEMO_GRAPH))
    return jsonify({
        "project_id": pid,
        "node_count": node_count,
        "edge_count": edge_count,
        "status": "ready",
    })


@app.route("/api/projects/<pid>/demo/welding", methods=["POST"])
def load_welding_demo_into_project(pid):
    """Replace the selected project's graph with the welding demo graph."""
    db = get_db()
    row = db.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        db.close()
        return jsonify({"error": "Project not found"}), 404

    now = datetime.utcnow().isoformat()
    db.execute(
        "UPDATE projects SET schema_def=?, updated_at=? WHERE id=?",
        (WELDING_SCHEMA_DEF, now, pid),
    )
    db.commit()
    db.close()

    clear_project_graph(pid)
    node_count, edge_count = insert_graph_data(pid, remap_graph_node_ids(WELDING_DEMO_GRAPH))
    return jsonify({
        "project_id": pid,
        "node_count": node_count,
        "edge_count": edge_count,
        "status": "ready",
    })


# ─ Stats ─
@app.route("/api/projects/<pid>/stats", methods=["GET"])
def get_project_stats(pid):
    data = get_graph_data(pid)
    label_counts = {}
    for n in data["nodes"]:
        lbl = n.get("label", "Unknown")
        label_counts[lbl] = label_counts.get(lbl, 0) + 1
    rel_counts = {}
    for e in data["edges"]:
        rt = e.get("type", "UNKNOWN")
        rel_counts[rt] = rel_counts.get(rt, 0) + 1
    return jsonify({
        "node_count": len(data["nodes"]),
        "edge_count": len(data["edges"]),
        "label_distribution": label_counts,
        "relation_distribution": rel_counts,
    })


def load_configured_signal_scripts():
    """Import configured project scripts once at process startup."""
    db = get_db()
    rows = db.execute(
        "SELECT id, signal_code_path FROM projects "
        "WHERE signal_code_path IS NOT NULL AND signal_code_path != ''"
    ).fetchall()
    db.close()
    loaded_paths = set()
    for row in rows:
        try:
            path = resolve_signal_code_path(row["signal_code_path"])
            if path in loaded_paths:
                continue
            loaded_paths.add(path)
            module_name = f"kg_signal_source_{uuid.uuid5(uuid.NAMESPACE_URL, str(path)).hex}"
            spec = importlib.util.spec_from_file_location(module_name, path)
            if not spec or not spec.loader:
                raise ImportError(f"无法创建模块加载器：{path}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as exc:
            print(f"Signal source load failed for project {row['id']}: {exc}")


if os.getenv("KG_SKIP_BOOTSTRAP") != "1":
    load_configured_signal_scripts()


# ── Main ────────────────────────────────────────────────
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=True)
