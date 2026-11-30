# 焊接缺陷检测知识图谱

一个面向教学与研究演示的焊接缺陷知识图谱平台。项目使用 Neo4j 存储实体和关系，Flask 提供 API，Vue 3 + ECharts 完成交互式可视化。内置离线焊接 Demo，不配置 API Key 也能完整体验。

![焊接缺陷知识图谱演示](docs/demo.png)

## 主要功能

- 管理知识图谱项目，查看节点、关系和统计信息。
- 可视化、新增、编辑和删除图谱节点与关系。
- 支持 TXT、CSV、JSON、DOCX、PDF、XLSX 和 Markdown 文件。
- 内置焊接缺陷、样本、图像、波形、工艺因素和检测方法的离线 Demo。
- 可选调用 DeepSeek 或 OpenAI-compatible API 从文本自动抽取实体关系。
- 支持长文本分块抽取、规则节点合并和带人工确认的 AI 语义融合。
- 内置多信号检查器 Demo：Python 装饰器注册检查函数，异常信号按节点属性过滤、传播并聚合告警。
- 缺陷诊断工作台支持连续数据回放、异常报警和知识图谱原因回溯。

## 架构

```text
Browser :3000
    | /api
    v
Nginx (Vue static files) --> Flask/Gunicorn :5001
                                |       |
                                v       v
                            Neo4j     SQLite/uploads
```

Docker Compose 会为 Neo4j、SQLite 和上传文件创建命名卷，普通的停止和重启不会丢失数据。

## 一键启动

### 前置条件

- Docker Desktop，或 Docker Engine + Docker Compose v2
- 至少 4 GB 可用内存

```bash
git clone <your-repository-url>
cd welding-defect-knowledge-graph
cp .env.example .env
docker compose up --build
```

容器全部健康后访问：

| 服务 | 地址 | 说明 |
| --- | --- | --- |
| 前端 | http://localhost:3000 | 项目主界面 |
| 后端健康检查 | http://localhost:5001/api/health | API 与 Neo4j 状态 |
| Neo4j Browser | http://localhost:7474 | 用户名 `neo4j`，密码见 `.env` |

打开前端后点击“打开焊接 Demo”即可载入离线样例。AI 抽取是可选功能，未配置 API Key 不影响项目管理、图谱编辑和 Demo。

点击“打开多信号检查器 Demo”可手动输入 JSON 或播放内置样例流。电压检查器会区分 `voltage.low` 与 `voltage.high`，下游节点仅接收它们在 `accepted_signals` 中声明的信号。

任意普通项目也可以直接使用检查器：在现有节点属性编辑器中添加 `checker_key`、`input_field` 和“文本列表”类型的 `accepted_signals`，再点击图谱工具栏的“运行检查器”。AI 抽取、人工审核、规则合并和 AI 融合可与该运行方式并用。
数据输入也可以作为 `DataType` 节点建模，用 `FEEDS_CHECKER` 关系连接检查器；该关系只表示数据依赖，不参与 `SIGNALS_TO` 异常信号传播。

常用命令：

```bash
docker compose up -d --build      # 后台启动或更新
docker compose logs -f            # 查看日志
docker compose down               # 停止，保留数据
docker compose down --volumes     # 停止并删除所有项目数据
```

## 环境变量

将 `.env.example` 复制为 `.env` 后修改。`.env` 已被 Git 忽略。

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `NEO4J_PASSWORD` | `change-me-before-sharing` | 本地 Neo4j 密码 |
| `FRONTEND_PORT` | `3000` | 前端宿主机端口 |
| `BACKEND_PORT` | `5001` | 后端宿主机端口 |
| `DEEPSEEK_API_KEY` | 空 | 启用 DeepSeek 抽取 |
| `OPENAI_API_KEY` | 空 | 启用其他 OpenAI-compatible 服务 |
| `LLM_CHUNK_CHARS` | `1200` | 按段落或句子边界切分的目标分块大小 |
| `LLM_CHUNK_OVERLAP_CHARS` | `120` | 相邻分块及一次性截断兜底的重叠字符数 |
| `LLM_MAX_CHUNKS` | `48` | 单次最大分块数；不足以覆盖全文时明确报错 |
| `LLM_CHUNK_CONCURRENCY` | `3` | 并行抽取的最大分块数 |

两类 LLM 配置同时存在时优先使用项目请求中的配置，其次为 DeepSeek 环境变量。默认模型为 `deepseek-v4-flash`；对 DeepSeek V4 的结构化 JSON 请求会关闭 thinking，以缩短抽取时间。不要将真实 Key 提交到 Git。

文档上传会先并行分块抽取。单个分块输出被截断时只会再二分一次；任一兜底子块仍截断就跳过该原始分块，所有分块都失败时上传才报错。

## 本地开发

开发环境建议使用 Python 3.11、Node.js 22 和 Corepack/pnpm。Neo4j 仍由 Docker 运行。

```bash
./scripts/start_demo.sh
```

该脚本会自动创建 `backend/.venv`，使用清华 PyPI 和 npmmirror 安装依赖，然后启动三个服务。可用 `PYPI_INDEX_URL`、`PNPM_REGISTRY`、`BACKEND_PORT` 和 `FRONTEND_PORT` 覆盖默认值。

也可分别运行：

```bash
docker compose up -d neo4j

cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
PORT=5001 python app.py

cd frontend/kg-frontend
corepack enable
pnpm install --frozen-lockfile
VITE_API_TARGET=http://localhost:5001 pnpm dev
```

## 诊断模型

后端可在没有模型权重时启动。诊断 API 可以接收外部模型的分类结果，工作台的本地推理功能需要另行安装模型环境。模型状态可通过 `GET /api/diagnosis/model/status` 查看，缺少组件时会返回 HTTP 503 和缺失文件列表。

`model_adapter/multimodal_v2/` 存放适配器源码、依赖清单和模型文件校验清单。将对应的 `.pt` 和 `.joblib` 文件放进 `models/`，并在兼容的 Python 环境中安装该目录的 `requirements.txt`。本地运行时默认使用适配器目录下的 `.venv/bin/python`。

使用 Docker 推理时，通过 Compose 覆盖文件将准备好的模型目录挂载到后端，并设置容器内的路径。模型目录需要允许写入临时数据，Python 环境须在与后端容器兼容的 Linux 环境中创建。

```yaml
services:
  backend:
    volumes:
      - /absolute/path/to/multimodal_v2:/opt/welding-model
    environment:
      MULTIMODAL_MODEL_ROOT: /opt/welding-model
      MULTIMODAL_MODEL_PYTHON: /opt/welding-model/.venv/bin/python
```

## 测试

```bash
backend/.venv/bin/python -m pytest -m "not integration"
cd frontend/kg-frontend
pnpm run type-check
pnpm run build
```

真实模型集成测试默认跳过，需显式启用：

```bash
RUN_LLM_INTEGRATION_TESTS=1 \
DEEPSEEK_API_KEY=your-key \
backend/.venv/bin/python -m pytest -m integration -vv
```

## 项目结构

```text
backend/                 Flask API、焊接 Schema 与后端测试
frontend/kg-frontend/    Vue 3 前端与 Nginx 容器配置
neo4j/                   Cypher 初始化与查询示例
data/sample/             用户可放置的样例数据目录
docs/                    项目报告、提示词和演示图
scripts/                 开发启动、清理和导出工具
test_data/               可公开的轻量测试文本
```

## 常见问题

**Neo4j 密码修改后无法登录**

Neo4j 初次创建数据卷时保存密码，后续只修改 `.env` 不会重置已有数据。开发期可执行 `docker compose down --volumes` 删除数据后重建。

**5001 或 3000 端口被占用**

在 `.env` 中修改 `BACKEND_PORT` 或 `FRONTEND_PORT`。使用 Docker 时，前端仍通过内部服务名访问后端，无需额外修改代理。

**pip 下载慢**

本地脚本默认使用清华 PyPI 源。需要其他源时设置 `PYPI_INDEX_URL`。本项目不使用 Kivy、Cython 或 pyjnius，无需应用相关兼容补丁。

## 安全说明

当前 Compose 配置面向单机教学和研究演示，会将 Neo4j Browser 和后端端口映射到宿主机。在公网或生产环境使用前，必须更换强密码、限制端口暴露、启用 HTTPS、增加身份验证，并对上传文件和 LLM 费用设置限制。

## 来源与许可证

本项目基于 [eryueniaobp/knowledge-graph-platform](https://github.com/eryueniaobp/knowledge-graph-platform) 改造，上游 README 声明采用 MIT License。本项目保留来源说明，并以 [MIT License](LICENSE) 发布。

Copyright (c) 2026 flyingsand.
