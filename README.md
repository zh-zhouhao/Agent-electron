# Electron Learning

这是一个使用 Electron、TypeScript 和原生 C++ MCP Server 的桌面 Agent 工程。迁移后的工程保留原有聊天、MCP 工具调用、会话历史、长期知识、流式输出、Worker 计算和 Windows IPC benchmark 业务逻辑。

## 工程入口

- Electron 主进程入口位于 `src/main/index.ts`
- Preload 安全桥接位于 `src/preload/index.ts`
- 聊天页面入口位于 `src/renderer/src/main.ts`
- Agent 与 MCP 模块位于 `src/main/application/agent` 和 `src/main/infrastructure/mcp`
- Agent 工作流位于 `src/main/application/workflows`
- 模型适配位于 `src/main/infrastructure/model`
- 任务状态和取消位于 `src/main/application/tasks`
- 联调示例位于 `examples/mcp`
- C++ MCP 工程位于 `src-tool/mcp-cpp`

## 本地配置

复制 `config/app.config.default.json` 为 `config/app.config.local.json`，填写 C++ MCP Server 路径和 DeepSeek API Key。`config/app.config.local.json` 已加入 Git 忽略规则，避免把本机配置提交到版本库。

```json
{
  "mcpCppExe": "D:\\path\\to\\mcp-server.exe",
  "deepseekApiKey": ""
}
```

## 开发和检查

```powershell
npm install
npm run dev
npm run check
npm run build
```

## C++ MCP Server

```powershell
Push-Location src-tool/mcp-cpp
cmake --preset windows-vs2022
cmake --build --preset windows-release
node tests/stdio-smoke.js
Pop-Location
```

C++ Server 提供 `calculator`、`get-current-time`、`prime-count`、`echo-big`、`read-file`、`write-file` 和 `list-dir` 工具。Electron 打包前执行 `npm run native:build`，脚本会把产物暂存到 `.packaging/native` 并交给 electron-builder 放入安装包资源目录。

更完整的目录职责和调用链见 [docs/architecture.md](docs/architecture.md)。
联调和学习入口见 [examples/README.md](examples/README.md)。
