# 工程结构与运行链路

## 目录职责

```text
electron-app/
├─ src/main/
│  ├─ index.ts                 Electron 生命周期入口
│  ├─ bootstrap/               窗口创建和启动装配
│  ├─ interfaces/ipc/          渲染层 IPC 适配器
│  ├─ application/agent/       Agent 主循环、运行时策略和模型编排
│  ├─ application/tasks/       任务状态、取消和生命周期
│  ├─ application/workflows/   多轮 Agent 工作流和步骤编排
│  ├─ domain/                  任务和领域模型
│  ├─ infrastructure/model/   DeepSeek/OpenAI 兼容模型适配
│  ├─ infrastructure/mcp/     MCP 协议、传输、聚合和工具
│  ├─ infrastructure/skills/  Markdown 技能定义和本地工具
│  ├─ infrastructure/config/  配置加载与校验
│  ├─ infrastructure/persistence/ 会话历史持久化
│  ├─ infrastructure/rag/     长期知识持久化与检索
│  └─ infrastructure/workers/ CPU 密集计算 Worker
├─ src/preload/                contextBridge 安全边界和类型声明
├─ src/renderer/               聊天页面、样式和渲染入口
├─ src/shared/                 主进程与渲染进程共享的类型和纯函数
├─ src-tool/mcp-cpp/           独立 C++ MCP Server 工程
├─ config/                     默认配置和本机配置
└─ scripts/                    原生构建暂存和打包校验脚本
```

## 一次聊天请求的执行步骤

`src/renderer/src/chat/chat-controller.ts` 收集输入并调用 `window.api.chat`。

1. Preload 通过 `ipcRenderer.invoke('chat')` 把消息和会话编号转发给主进程。
2. IPC 适配器把请求交给 `TaskManager`，创建取消信号并记录任务状态。
3. IPC 读取会话历史，通过 `mcp/connect.ts` 取得工具聚合器，并将它们交给 Agent。
4. `agent-workflow.ts` 获取工具清单并请求模型，根据模型返回的工具名选择本地 Skill 工具或 MCP 工具。
5. MCP 调用由 `hub/mcp-hub.ts` 查找所属 Server，经对应客户端和传输层发出。
6. 工具结果回到 Agent 循环，模型生成最终答复，同时通过 `chat-token` 推送流式文本。
7. 主进程把用户消息和最终答复写回 `userData/chat-sessions.json`，渲染进程刷新会话列表。

## MCP 代码阅读顺序

本地 C++ 工具从模型决策到 stdio 收发的时序图、代码调用树和断点见 [Agent 调用本地 C++ MCP 工具](agent-to-mcp-cpp.md)。

```text
src/main/infrastructure/mcp/
├─ connect.ts                  组装客户端，返回主进程共享的 McpHub
├─ hub/                        汇总工具、按工具名路由、限制并发和速率
├─ client/                     将工具操作转换为 JSON-RPC 请求
├─ protocol/                   共享的请求、响应、工具和传输类型
├─ transport/                  stdio、HTTP 和进程内传输实现
└─ server/                     TypeScript 服务端、stdio 入口与内置工具
```

1. **初始化**从 `connect.ts` 的 `getMcpHub()` 开始。这里为本地 C++ 服务创建 stdio 客户端，配置 `MCP_REMOTE_URL` 后也注册 HTTP 客户端。
2. **发现工具**看 `hub/mcp-hub.ts` 的 `listTools()`。它汇总各客户端返回的工具定义，并记录工具名对应的服务。
3. **执行工具**从 `McpHub.callTool()` 进入 `client/mini-mcp-client.ts`。客户端生成 `tools/call` 请求，然后由 `transport/` 下的实现传送并读取响应。
4. **查看服务端**时，本地 C++ 的入口在 `src-tool/mcp-cpp/src/apps/mcp_server.cpp`，接收请求和分发工具的代码分别在 `transport/stdio_server.cpp` 和 `protocol/mcp_server.cpp`。TypeScript 示例从 `server/stdio-server.ts` 进入，将请求交给 `mini-mcp-server.ts` 分发，工具在 `builtin-tools.ts` 中。

## Skill 代码阅读顺序

普通工具如何执行、Skill 如何激活并开放专属工具，见 [Agent 的工具调用与 Skill 激活链路](agent-tools-and-skills.md)。

1. 从 [内置 Skill](../src/main/infrastructure/skills/builtins) 看会议纪要和贷款计算的 Markdown 定义。贷款工具的 TypeScript 实现也在这里。
2. 在 [`skill-catalog.ts`](../src/main/infrastructure/skills/skill-catalog.ts) 查看 Markdown 的读取和工具名绑定。Agent 激活 Skill 后，将说明交给模型，并在需要时调用已绑定的本地工具。
3. 通过桌面应用的「房贷示例」查看 Skill 激活和本地工具的执行结果。[操作步骤](../README.md#内置房贷示例)

## 分层规则

- `interfaces` 只处理 Electron IPC 和输入输出转换。
- `application` 编排用例，决定 Agent、任务和工作流的执行顺序。
- `domain` 保存不依赖 Electron 的状态模型和业务概念。
- `infrastructure` 负责模型、MCP、文件、配置和 Worker 等外部适配。
- `shared` 只放跨进程共享的类型和纯函数。

## 函数实现注释约定

核心入口使用分步骤注释，便于从输入、处理到输出追踪实现。

```ts
// 1. 校验输入并准备依赖。
// 2. 执行业务处理并保留错误边界。
// 3. 返回结果或通知调用方。
function example(): void {
  // 具体实现
}
```

## 构建入口

```powershell
npm install
npm run dev
npm run check
npm run build
npm run native:build
npm run package:win
```

`scripts/prepare-native.mjs` 默认从 `src-tool/mcp-cpp` 构建 C++ Server，也支持使用 `MCP_CPP_PROJECT_DIR` 或 `MCP_CPP_EXE` 指向外部工程和预编译文件。
