#!/usr/bin/env python3
"""Export the current Neo4j knowledge graphs to portable JSON and CSV files."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sqlite3
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from neo4j import GraphDatabase


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "backend" / "knowledge.db"
DEFAULT_OUTPUT_ROOT = ROOT / "exports"


def json_value(value: Any) -> Any:
    """Convert Neo4j values into JSON-serializable values."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_value(item) for item in value]
    if hasattr(value, "iso_format"):
        return value.iso_format()
    return str(value)


def safe_name(value: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "_", value).strip("._")
    return cleaned or "project"


def load_projects(db_path: Path, selected_ids: list[str]) -> list[dict[str, Any]]:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            "SELECT id, name, description, schema_def, created_at, updated_at "
            "FROM projects ORDER BY updated_at DESC, id"
        ).fetchall()
    finally:
        connection.close()

    projects = [dict(row) for row in rows]
    if selected_ids:
        wanted = set(selected_ids)
        projects = [project for project in projects if project["id"] in wanted]
        missing = wanted - {project["id"] for project in projects}
        if missing:
            raise ValueError(f"项目不存在: {', '.join(sorted(missing))}")
    return projects


def export_project(session: Any, project: dict[str, Any]) -> dict[str, Any]:
    project_id = project["id"]
    node_query = """
        MATCH (n {project_id: $project_id})
        RETURN n.node_id AS node_id, n.name AS name, labels(n) AS labels,
               properties(n) AS properties
        ORDER BY node_id
    """
    edge_query = """
        MATCH (source {project_id: $project_id})-[r]->(target {project_id: $project_id})
        RETURN source.node_id AS source, target.node_id AS target,
               type(r) AS type, properties(r) AS properties
        ORDER BY source, target, type
    """

    nodes = []
    for record in session.run(node_query, project_id=project_id):
        properties = dict(record["properties"] or {})
        properties.pop("node_id", None)
        properties.pop("project_id", None)
        properties.pop("name", None)
        labels = list(record["labels"] or [])
        nodes.append(
            {
                "id": record["node_id"],
                "name": record["name"] or record["node_id"],
                "label": labels[0] if labels else "Entity",
                "labels": labels,
                "properties": json_value(properties),
            }
        )

    edges = []
    for record in session.run(edge_query, project_id=project_id):
        properties = dict(record["properties"] or {})
        properties.pop("project_id", None)
        edges.append(
            {
                "source": record["source"],
                "target": record["target"],
                "type": record["type"],
                "properties": json_value(properties),
            }
        )

    return {
        "project": json_value(project),
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges,
    }


def write_json(path: Path, data: Any) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def write_csv_files(output_dir: Path, graph: dict[str, Any]) -> None:
    node_path = output_dir / "nodes.csv"
    with node_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file, fieldnames=["id", "name", "label", "labels", "properties"]
        )
        writer.writeheader()
        for node in graph["nodes"]:
            writer.writerow(
                {
                    "id": node["id"],
                    "name": node["name"],
                    "label": node["label"],
                    "labels": json.dumps(node["labels"], ensure_ascii=False),
                    "properties": json.dumps(node["properties"], ensure_ascii=False),
                }
            )

    edge_path = output_dir / "edges.csv"
    with edge_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file, fieldnames=["source", "target", "type", "properties"]
        )
        writer.writeheader()
        for edge in graph["edges"]:
            writer.writerow(
                {
                    "source": edge["source"],
                    "target": edge["target"],
                    "type": edge["type"],
                    "properties": json.dumps(edge["properties"], ensure_ascii=False),
                }
            )


def cypher_identifier(value: str) -> str:
    return "`" + value.replace("`", "``") + "`"


def cypher_value(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        escaped = (
            value.replace("\\", "\\\\")
            .replace("'", "\\'")
            .replace("\r", "\\r")
            .replace("\n", "\\n")
            .replace("\t", "\\t")
        )
        return f"'{escaped}'"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(cypher_value(item) for item in value) + "]"
    return cypher_value(json.dumps(value, ensure_ascii=False, sort_keys=True))


def cypher_map(properties: dict[str, Any]) -> str:
    return "{" + ", ".join(
        f"{cypher_identifier(str(key))}: {cypher_value(value)}"
        for key, value in sorted(properties.items())
    ) + "}"


def write_cypher_file(output_dir: Path, graph: dict[str, Any]) -> None:
    """Write a self-contained Neo4j import script with no APOC dependency."""
    project = graph["project"]
    project_id = project["id"]
    lines = [
        "// 焊接缺陷检测知识图谱 Neo4j 导入脚本",
        f"// 项目: {project.get('name', project_id)} ({project_id})",
        f"// 节点: {graph['node_count']}  关系: {graph['edge_count']}",
        "// 脚本使用 MERGE，重复执行不会重复创建同一节点或关系。",
        "",
    ]

    for node in graph["nodes"]:
        label = cypher_identifier(node["label"] or "Entity")
        identity = {
            "node_id": node["id"],
            "project_id": project_id,
        }
        properties = {
            **node["properties"],
            **identity,
            "name": node["name"],
        }
        lines.append(
            f"MERGE (n:{label} {cypher_map(identity)}) "
            f"SET n += {cypher_map(properties)};"
        )

    lines.append("")
    for edge in graph["edges"]:
        relation_type = cypher_identifier(edge["type"] or "RELATED_TO")
        properties = {**edge["properties"], "project_id": project_id}
        lines.extend(
            [
                f"MATCH (a {cypher_map({'node_id': edge['source'], 'project_id': project_id})})",
                f"MATCH (b {cypher_map({'node_id': edge['target'], 'project_id': project_id})})",
                f"MERGE (a)-[r:{relation_type} "
                f"{cypher_map({'project_id': project_id})}]->(b)",
                f"SET r += {cypher_map(properties)};",
            ]
        )

    (output_dir / "import.cypher").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_import_readme(output_dir: Path, graph: dict[str, Any]) -> None:
    project = graph["project"]
    content = f"""# 独立导入说明

本目录包含项目“{project.get('name', project['id'])}”的 {graph['node_count']} 个节点和 {graph['edge_count']} 条关系。

## 导入 Neo4j

只需要目标电脑已安装 Neo4j，不需要原项目、Python 或 Flask。在本目录中执行：

```bash
cypher-shell -a bolt://localhost:7687 -u neo4j -p '你的密码' -f import.cypher
```

Neo4j Desktop 自带 `cypher-shell`；如果命令未加入 PATH，可从 Neo4j Desktop 中打开对应 DBMS 的 Terminal 后再执行。

`import.cypher` 使用 `MERGE`，可重复执行。它不会清空目标数据库中的其他图数据。

## 其他格式

- `graph.json`：完整图数据，适合程序化导入。
- `nodes.csv` 和 `edges.csv`：适合 Excel、Gephi 或其他图工具处理。
"""
    (output_dir / "IMPORT_README.md").write_text(content, encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", action="append", default=[])
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--neo4j-uri", default=os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"))
    parser.add_argument("--neo4j-user", default=os.getenv("NEO4J_USER", "neo4j"))
    parser.add_argument("--neo4j-password", default=os.getenv("NEO4J_PASS", "knowledge2024"))
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    projects = load_projects(args.db_path, args.project_id)
    if not projects:
        raise RuntimeError("没有可导出的项目")

    timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    export_dir = args.output_root.resolve() / f"knowledge_graph_{timestamp}"
    export_dir.mkdir(parents=True, exist_ok=False)

    driver = GraphDatabase.driver(
        args.neo4j_uri, auth=(args.neo4j_user, args.neo4j_password)
    )
    try:
        with driver.session() as session:
            graphs = [export_project(session, project) for project in projects]
    finally:
        driver.close()

    combined = {
        "format": "welding-knowledge-graph-export",
        "format_version": 1,
        "exported_at": datetime.now().astimezone().isoformat(),
        "project_count": len(graphs),
        "total_node_count": sum(graph["node_count"] for graph in graphs),
        "total_edge_count": sum(graph["edge_count"] for graph in graphs),
        "projects": graphs,
    }
    write_json(export_dir / "knowledge_graph.json", combined)

    project_summaries = []
    for graph in graphs:
        project = graph["project"]
        project_dir = export_dir / safe_name(project["id"])
        project_dir.mkdir()
        write_json(project_dir / "graph.json", graph)
        write_csv_files(project_dir, graph)
        write_cypher_file(project_dir, graph)
        write_import_readme(project_dir, graph)
        project_summaries.append(
            {
                "id": project["id"],
                "name": project["name"],
                "node_count": graph["node_count"],
                "edge_count": graph["edge_count"],
                "directory": project_dir.name,
            }
        )

    exported_files = sorted(
        path for path in export_dir.rglob("*") if path.is_file()
    )
    manifest = {
        "format": combined["format"],
        "format_version": combined["format_version"],
        "exported_at": combined["exported_at"],
        "projects": project_summaries,
        "files": [
            {
                "path": str(path.relative_to(export_dir)),
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
            for path in exported_files
        ],
    }
    write_json(export_dir / "manifest.json", manifest)
    archive_path = Path(shutil.make_archive(str(export_dir), "zip", export_dir))

    print(
        json.dumps(
            {
                "export_directory": str(export_dir),
                "archive": str(archive_path),
                "project_count": combined["project_count"],
                "node_count": combined["total_node_count"],
                "edge_count": combined["total_edge_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
