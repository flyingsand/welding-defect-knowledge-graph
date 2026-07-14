# Contributing

感谢你帮助改进焊接缺陷检测知识图谱。

## 开发流程

1. Fork 仓库并从 `main` 创建功能分支。
2. 按 README 的“本地开发”章节安装 Python 3.11 和 pnpm 依赖。
3. 让修改保持聚焦，不要提交 `.env`、API Key、数据库、上传文件或构建产物。
4. 提交前运行后端测试、前端类型检查和生产构建。
5. 创建 Pull Request，说明问题、解决方式和验证结果。

## 提交前检查

```bash
backend/.venv/bin/python -m pytest -m "not integration"
cd frontend/kg-frontend
pnpm run type-check
pnpm run build
```

新增行为应带针对性测试。依赖真实 LLM 的测试必须使用 `integration` marker 并保持默认跳过。
