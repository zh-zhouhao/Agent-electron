# 工程结构与协作

Electron 的渲染进程通过 Preload 与主进程通信。主进程按需启动本地 Python Agent，由它发起模型请求和工具调用。C++ 工具服务与独立知识服务各有自己的入口。开发时可从下表按业务定位代码。

```mermaid
flowchart TB
    UI[Electron Renderer] -->|window.api| P[Preload]
    P -->|Electron IPC| M[主进程 · 任务和会话]
    M -->|带 requestId 的 JSON 行| A[Python Agent]
    A --> G[LangGraph 工作流]
    G --> L[LangChain ChatDeepSeek]
    G --> T[ToolSession]
    G --> K[KnowledgeBase]
    T --> S[内置 Skill 与本地函数]
    T -->|stdio JSON-RPC| C[C++ MCP Server]
    T -->|HTTP JSON 或 SSE| R[远程 Mini MCP]
    K --> F[本地反思记忆 knowledge.json]
    K -->|未配置服务| D[(本机 SQLite + sqlite-vec)]
    K -->|已配置服务| H[FastAPI 知识服务]
    H --> Cache[工作区检索缓存]
    H --> DB[(服务端 SQLite + sqlite-vec)]
```

## 目录与修改位置

| 模块                                                                                                                                       | 负责的行为                                    | 新需求举例                     |
| ------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------- | ------------------------------ |
| [renderer/src/chat](../src/renderer/src/chat)                                                                                              | 输入、流式文字、步骤和会话切换                | 增加停止按钮反馈               |
| [renderer/src/knowledge](../src/renderer/src/knowledge)                                                                                    | 知识库弹窗、上传提示、删除确认                | 显示额外的文档元数据           |
| [preload](../src/preload) 和 [shared](../src/shared)                                                                                       | 业务 API 白名单、渲染端契约                   | 新增文档预览类型与方法         |
| [main/interfaces/ipc](../src/main/interfaces/ipc)                                                                                          | 原生文件选择、参数检查、事件推送              | 允许新增文件类型时定义选择范围 |
| [main/application/tasks](../src/main/application/tasks)                                                                                    | 同一会话的任务互斥、状态和取消                | 查询本轮状态                   |
| [main/infrastructure](../src/main/infrastructure)                                                                                          | Python 生命周期、持久化、配置、Worker         | 变更开发和安装版的程序路径     |
| [desktop_agent/ipc/stdio_server.py](../python/desktop_agent/ipc/stdio_server.py) 和 [protocol.py](../python/desktop_agent/ipc/protocol.py) | 校验命令、创建协程、按请求取消                | 新增知识库命令                 |
| [desktop_agent/workflow](../python/desktop_agent/workflow)                                                                                 | 状态图、检索时机、反思和收尾                  | 加入人工审批节点、调整最多轮数 |
| [desktop_agent/deepseek_model.py](../python/desktop_agent/deepseek_model.py)                                                               | ChatDeepSeek 连接、流式组装、模型重试         | 接入另一个模型提供商           |
| [desktop_agent/tools](../python/desktop_agent/tools)                                                                                       | Skill 目录、业务函数、MCP 发现与执行          | 增加贷款以外的确定性计算       |
| [desktop_agent/knowledge](../python/desktop_agent/knowledge)                                                                               | 本机与远程存储选择、本地反思记忆、HTTP 客户端 | 增加企业知识库适配器           |
| [knowledge_core](../python/knowledge_core)                                                                                                 | 文档校验、切片、向量生成与 SQLite 检索        | 更换向量表示或检索算法         |
| [knowledge_service](../python/knowledge_service)                                                                                           | 可选的单工作区 HTTP 服务和共享缓存            | 接入企业的权限或缓存系统       |
| [native/mcp-server](../native/mcp-server)                                                                                                  | 原生工具、简化 JSON-RPC 服务、独立基准        | 注册一个新的 C++ 工具          |
| [examples/mcp](../examples/mcp)                                                                                                            | 独立的 TS 联调与基准程序                      | 对比 Node 与 C++ 性能          |

### 先找入口，再跟踪实现

| 入口                                                                        | 继续阅读                                                                                                                                    |
| --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| [主进程启动](../src/main/index.ts)                                          | [IPC 注册清单](../src/main/interfaces/ipc/register-ipc-handlers.ts) 分别装配聊天、知识库、会话和桌面示例                                    |
| [页面初始化](../src/renderer/src/main.ts)                                   | 分别调用 `initChat` 和 `initKnowledge`                                                                                                      |
| [本地 Python 进程](../python/desktop_agent/__main__.py)                     | `StdioServer.dispatch` 将聊天交给 `Agent.run`，文档命令交给 [KnowledgeBase](../python/desktop_agent/knowledge/knowledge_base.py)            |
| [独立知识服务](../python/knowledge_service/app.py)                          | `Workspace` 管理工作区缓存，复用 [SQLite 存储](../python/knowledge_core/sqlite_store.py)                                                    |
| [C++ 标准输入输出服务](../native/mcp-server/src/apps/stdio_server_main.cpp) | [传输层](../native/mcp-server/src/transport/stdio_server.cpp) 收发消息，[协议层](../native/mcp-server/src/protocol/mcp_server.cpp) 分发请求 |

### 分层时如何判断

- **业务规则**放在与业务对应的纯函数或模型里。例如 `LoanTerms` 和 `calculate_loan` 只关心参数和公式。文档 ID 和切片规则在 `knowledge_core/documents.py`，桌面端和服务端共用一份实现。
- **用例编排**关心执行顺序。例如 `workflow/graph.py` 决定“何时结束”，`workflow/nodes.py` 决定“这一步读取什么、返回什么”。图中不解析 HTTP 报文。
- **适配器**封装外部依赖。例如 `tools/mcp/transports.py` 负责 stdio 与 HTTP，`knowledge_core/sqlite_store.py` 负责 SQL，`main/infrastructure/agent` 负责子进程管理。
- **界面与协议**只传递结果和命令。上传文档只会索引文本，不能在运行时注册 Python 函数。Renderer 无原始 IPC 通道或文件系统对象。

### 命名与依赖约定

- TypeScript 业务文件用小写短横线，IPC 处理器以 `-handlers.ts` 结尾。渲染进程和主进程共用的类型放在 `src/shared/`。仅主进程和 Worker 使用的计算示例留在 `infrastructure/workers/`。
- Python 源码使用下划线。桌面端与服务端都可以依赖 `knowledge_core`，共享层不导入客户端或服务端模块。包的 `__init__.py` 只提供说明和公共导出。
- C++ 只有 `src/apps/*_main.cpp` 定义程序入口。传输、协议、工具和基准各自独立，外部头文件放入 `third_party/`。可执行文件名称由 CMake 目标决定。
- `native/mcp-server/` 保存源码，`.packaging/native/` 是打包暂存目录，发行版从 `resources/native/` 启动。新增原生组件时，在 `native/` 下按组件职责建目录。

## TypeScript 与 Python 的协议

两端分别是 [AgentProcess](../src/main/infrastructure/agent/agent-process.ts) 和 [StdioServer](../python/desktop_agent/ipc/stdio_server.py)。UTF-8 每行一个 JSON，正文换行由 JSON 转义。协议事件只走 stdout，诊断走 stderr。以下四行展示正常对话的简化记录。

```jsonl
{"v":1,"requestId":"r1","command":"chat","payload":{"message":"你好","history":[]}}
{"v":1,"requestId":"r1","type":"step","data":"发现 0 个基础工具：无"}
{"v":1,"requestId":"r1","type":"token","data":"你好"}
{"v":1,"requestId":"r1","type":"done","data":{"reply":"你好","steps":["发现 0 个基础工具：无"],"metrics":{}}}
```

| 命令               | payload                              | 正常结果                       |
| ------------------ | ------------------------------------ | ------------------------------ |
| `chat`             | `message`、`history`，最多 20 条历史 | `reply`、`steps`、`metrics`    |
| `knowledge.list`   | 空对象                               | `mode`、`documents`            |
| `knowledge.import` | `name`、`text`                       | 操作后快照                     |
| `knowledge.delete` | `id`                                 | 操作后快照                     |
| `cancel`           | 沿用目标请求的 requestId             | 任务取消，停止后忽略迟到的消息 |

每次请求分配独立 ID，`sessionId` 仅用于 Electron 内的会话和任务。界面一次生成一条回复，知识库操作可独立进行。失败为 `error`，取消为 `cancelled`。进程异常退出会拒绝所有未完成请求，下一次命令再启动。写操作不会因进程重启自动重放。

## 合作开发约定

1. 提交业务变更时同时更新对应测试和文档。Python 的依赖同时提交 `pyproject.toml` 和 `uv.lock`，Node 依赖同时提交 `package.json` 和 `package-lock.json`。
2. 变更 IPC 时同时检查 `api.d.ts`、`preload/index.ts`、主进程和渲染调用方。变更 stdio 协议时同时检查 `AgentProcess`、`protocol.py` 和跨进程测试。破坏兼容的修改升级协议版本。
3. 工作流函数按动作命名。多步骤函数写出顺序和原因，清楚说明取消、重试与副作用。避免在业务函数中输出正文、密钥或文档。
4. 同一需求只保留一套生产实现。旧 TypeScript Agent 已迁到 Python，示例中的 MiniMcpClient 仅服务于基准实验。进入代码评审前运行 `npm run verify` 和 `npm run test:desktop`。
