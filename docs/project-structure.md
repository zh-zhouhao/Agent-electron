# 工程结构与协作

Electron 的渲染进程通过 Preload 与主进程通信。主进程按需启动本地 Python Agent，由它发起模型请求和工具调用。C++ 工具服务与独立知识服务各有自己的入口。开发时可从下表按业务定位代码。

```mermaid
flowchart TB
    UI[Electron Renderer] -->|window.api| P[Preload]
    P -->|Electron IPC| I[主进程 IPC 处理器]
    I --> M[应用服务 · 聊天、会话、知识库]
    M --> S1[TaskManager]
    M --> S2[SessionStore]
    M --> S3[readMarkdown]
    M --> B[AgentProcess]
    B -->|带 requestId 的 JSON 行| A[Python Agent]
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

## Electron 客户端的阅读顺序

```text
src/
├── main/
│   ├── index.ts                  应用生命周期入口
│   ├── bootstrap/                组装服务、创建窗口
│   ├── interfaces/ipc/           接收页面请求、选择文件、向原窗口推送
│   ├── application/
│   │   ├── chat/                 一轮问答的执行顺序与取消
│   │   ├── sessions/             会话摘要、问答配对、保留最近 20 条消息
│   │   ├── knowledge/            读取并提交文档、列出和删除文档
│   │   └── tasks/                任务互斥、取消信号和状态快照
│   └── infrastructure/
│       ├── agent/                启动 Python、传输请求和事件
│       ├── config/               读取配置、定位 C++ 工具
│       ├── filesystem/           读取 Markdown 并检查大小、编码
│       └── persistence/          读写 chat-sessions.json
├── preload/                      显式开放 window.api，隔离原始 Electron 对象
├── renderer/
│   ├── index.html                桌面页面
│   ├── assets/                   SVG 等静态资源
│   └── src/
│       ├── main.ts               加载样式、初始化聊天和知识库
│       ├── features/             chat/ 与 knowledge/ 各自管理界面事件
│       ├── styles/               全局与功能样式
│       └── utils/                Markdown 渲染
└── shared/
    ├── ipc/                      窗口 API 声明、方法与通道的映射
    └── types/                    聊天、会话、知识库和任务的数据结构
```

第一次打开项目，先读 [index.ts](../src/main/index.ts) 和 [createServices](../src/main/bootstrap/create-services.ts)，看启动时创建了哪些对象。再读 [registerIpcHandlers](../src/main/interfaces/ipc/register-ipc-handlers.ts)，看用户操作分别触发哪个处理器。启动时只注册回调，点击发送才会进入聊天业务。

以 `window.api.cancelChat(sessionId)` 为例，[Preload](../src/preload/index.ts) 按 [channels.ts](../src/shared/ipc/channels.ts) 把方法名 `cancelChat` 映射为 `cancel-chat`。主进程通过 [handleRequest](../src/main/interfaces/ipc/handle-request.ts) 使用同一份映射注册处理器。两端编译时都检查 [DesktopRequests](../src/shared/ipc/desktop-api.ts) 约定的参数和返回值，主进程运行时还会检查会话编号。

## 目录与修改位置

### 桌面端

| 模块                                                                       | 负责的行为                                     | 新需求举例                                   |
| -------------------------------------------------------------------------- | ---------------------------------------------- | -------------------------------------------- |
| [features/chat](../src/renderer/src/features/chat)                         | 输入、流式文字、执行步骤和会话切换             | 增加停止按钮反馈                             |
| [features/knowledge](../src/renderer/src/features/knowledge)               | 知识库弹窗、上传提示、删除确认                 | 显示额外的文档元数据                         |
| [preload](../src/preload) 和 [shared](../src/shared)                       | 业务 API 白名单、请求契约、数据类型            | 新增文档预览方法和返回类型                   |
| [main/interfaces/ipc](../src/main/interfaces/ipc)                          | 原生文件选择、参数检查、事件推送               | 修改选择框过滤条件                           |
| [ChatService](../src/main/application/chat/chat-service.ts)                | 本地命令、历史上下文、流式回调、取消处理       | 增加不需要访问模型的本地命令                 |
| [SessionService](../src/main/application/sessions/session-service.ts)      | 会话摘要、问答配对、保留条数                   | 改变会话标题规则                             |
| [KnowledgeService](../src/main/application/knowledge/knowledge-service.ts) | 组织文档导入和管理                             | 导入前增加业务校验                           |
| [TaskManager](../src/main/application/tasks/task-manager.ts)               | 任务互斥、状态和取消信号                       | 查询本轮状态                                 |
| [main/infrastructure](../src/main/infrastructure)                          | Python 生命周期、会话文件、文档读取、配置      | 改变程序查找路径或存储方式                   |
| [tests/main](../tests/main)                                                | 主进程应用服务与文件读写测试                   | 验证取消后的迟到回复不会被保存               |
| [examples/electron](../examples/electron)                                  | 独立的系统信息、主进程和 Worker 计算、定时推送 | 运行 `npm run example:electron` 观察事件循环 |

### Agent、知识服务与工具

| 模块                                                                                                                                       | 负责的行为                                    | 新需求举例                     |
| ------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------- | ------------------------------ |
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

| 入口                                                                        | 继续阅读                                                                                                                                                                    |
| --------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [主进程启动](../src/main/index.ts)                                          | [装配服务](../src/main/bootstrap/create-services.ts) → [注册 IPC](../src/main/interfaces/ipc/register-ipc-handlers.ts) → [创建窗口](../src/main/bootstrap/create-window.ts) |
| [页面初始化](../src/renderer/src/main.ts)                                   | 分别调用 `initChat` 和 `initKnowledge`                                                                                                                                      |
| [本地 Python 进程](../python/desktop_agent/__main__.py)                     | `StdioServer.dispatch` 将聊天交给 `Agent.run`，文档命令交给 [KnowledgeBase](../python/desktop_agent/knowledge/knowledge_base.py)                                            |
| [独立知识服务](../python/knowledge_service/app.py)                          | `Workspace` 管理工作区缓存，复用 [SQLite 存储](../python/knowledge_core/sqlite_store.py)                                                                                    |
| [C++ 标准输入输出服务](../native/mcp-server/src/apps/stdio_server_main.cpp) | [传输层](../native/mcp-server/src/transport/stdio_server.cpp) 收发消息，[协议层](../native/mcp-server/src/protocol/mcp_server.cpp) 分发请求                                 |

### 分层时如何判断

- **业务规则**放在与业务对应的纯函数或模型里。例如 `LoanTerms` 和 `calculate_loan` 只关心参数和公式。文档 ID 和切片规则在 `knowledge_core/documents.py`，桌面端和服务端共用一份实现。
- **用例编排**关心执行顺序。例如 `workflow/graph.py` 决定“何时结束”，`workflow/nodes.py` 决定“这一步读取什么、返回什么”。图中不解析 HTTP 报文。
- **适配器**封装外部依赖。例如 `tools/mcp/transports.py` 负责 stdio 与 HTTP，`knowledge_core/sqlite_store.py` 负责 SQL，`main/infrastructure/agent` 负责子进程管理。
- **界面与协议**只传递结果和命令。上传文档只会索引文本，不能在运行时注册 Python 函数。Renderer 无原始 IPC 通道或文件系统对象。

### 命名与依赖约定

- TypeScript 文件使用小写短横线命名，应用服务用 `-service.ts`，IPC 处理器用 `-handlers.ts`。业务类型在 `shared/types/` 内按用途拆分。
- 应用层声明所需接口，如 `ChatAgent`、`SessionRepository`。基础设施实现这些接口，`bootstrap/create-services.ts` 将实现传给服务。应用层可以在 Node 测试进程中直接运行。ESLint 检查应用层对 Electron、基础设施的直接依赖，也限制 IPC 层绕过应用服务。
- 系统信息、主线程计算、Worker 和每秒推送集中在 `examples/electron/`。它使用独立的窗口和 Preload，正式客户端无需启动示例定时器。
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
2. 变更 IPC 时同步检查 `shared/ipc/desktop-api.ts`、`shared/ipc/channels.ts`、`preload/index.ts`、主进程和渲染调用方。变更 stdio 协议时同时检查 `AgentProcess`、`protocol.py` 和跨进程测试。破坏兼容的修改升级协议版本。
3. 工作流函数按动作命名。多步骤函数写出顺序和原因，清楚说明取消、重试与副作用。避免在业务函数中输出正文、密钥或文档。
4. 同一需求只保留一套生产实现。旧 TypeScript Agent 已迁到 Python，示例中的 MiniMcpClient 仅服务于基准实验。进入代码评审前运行 `npm run verify` 和 `npm run test:desktop`。
