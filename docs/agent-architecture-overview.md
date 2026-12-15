# Agent 智能体整体技术架构总结

这个工程是一个 Electron 桌面 Agent。聊天界面由 TypeScript 实现，Electron 主进程负责编排任务和执行工具，DeepSeek 负责生成回复和提出工具请求。本地 C++ MCP Server 提供计算、时间和文件操作等工具。工程还包含 Markdown Skill、多会话历史、关键词知识检索，以及用于对比主线程和后台线程的 Worker 示例。

## 1. 模块层次

```mermaid
flowchart TB
    subgraph Desktop["Electron 桌面应用"]
        UI["渲染进程 · 聊天界面"]
        Bridge["Preload · window.api"]
        IPC["主进程 · IPC 处理器"]
        Task["任务层 · TaskManager"]
        Agent["应用层 · Agent 工作流"]
        Model["模型适配 · HTTP 请求与 SSE 解析"]
        Skill["Skill · Markdown 目录和本地工具"]
        Hub["MCP Hub · 发现、路由和限流"]
        Session["会话存储 · chat-sessions.json"]
        Knowledge["知识存储 · knowledge.json"]
    end
    UI <-->|"请求与流式事件"| Bridge
    Bridge <-->|"Electron IPC"| IPC
    IPC --> Task --> Agent
    IPC --> Session
    Agent --> Model
    Agent --> Skill
    Agent --> Hub
    Agent --> Knowledge
    Model <-->|"HTTP / SSE"| DeepSeek["DeepSeek API"]
    Hub <-->|"stdio / JSON-RPC"| Cpp["本地 C++ MCP Server"]
    Hub <-->|"HTTP / JSON-RPC"| Remote["可选远程 MCP Server"]
```

| 层次       | 主要入口                                                                                                                                                                                | 职责                                            |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| 桌面启动   | [主进程入口](../src/main/index.ts)、[窗口创建](../src/main/bootstrap/create-window.ts)                                                                                                  | 创建窗口、装载 Preload 和页面、注册 IPC         |
| 页面与桥接 | [聊天控制器](../src/renderer/src/chat/chat-controller.ts)、[Preload](../src/preload/index.ts)                                                                                           | 收集输入、发起聊天、显示流式文字和工具过程      |
| IPC 接口   | [处理器注册](../src/main/interfaces/ipc/register-ipc-handlers.ts)                                                                                                                       | 连接聊天、取消、会话管理和 Worker 等主进程功能  |
| 应用与任务 | [Agent 入口](../src/main/application/agent/agent-runner.ts)、[工作流](../src/main/application/workflows/agent-workflow.ts)、[任务管理器](../src/main/application/tasks/task-manager.ts) | 管理任务状态，控制模型和工具的执行顺序          |
| 基础设施   | `model/`、`mcp/`、`skills/`、`persistence/`、`rag/`、`config/`、`workers/`                                                                                                              | 提供外部模型、传输、磁盘存储、配置和线程能力    |
| 共享与原生 | [共享类型](../src/shared/types.ts)、[C++ 工程](../src-tool/mcp-cpp/README.md)                                                                                                           | 约定 IPC 数据结构，实现可独立运行的原生工具服务 |

## 2. 从点击发送到页面显示回答

```mermaid
sequenceDiagram
    participant UI as 聊天页面
    participant P as Preload
    participant I as 主进程 IPC
    participant A as Agent 工作流
    participant D as DeepSeek
    participant T as 本地工具或 MCP 服务

    UI->>P: 订阅 chat-token，调用 window.api.chat
    P->>I: invoke chat，传入问题和会话 ID
    I->>A: 启动任务并传入历史、McpHub、取消信号
    A->>A: 查工具清单，检索知识，组装 messages
    loop 模型轮次
        A->>D: POST /chat/completions
        D-->>A: SSE 文本分片和工具请求
        A-->>I: onToken 回调
        I-->>UI: chat-token 事件，经 Preload 转发
        opt 本轮请求使用工具
            A->>T: 按工具名和参数调用
            T-->>A: 执行结果
            A->>A: 按 tool_call_id 回填结果
        end
    end
    A-->>I: 返回最终回复和工具步骤
    I->>I: 保存本轮问答
    I-->>P: 返回 chat 结果
    P-->>UI: 渲染 Markdown 和工具调用过程
```

主进程创建窗口时开启 `contextIsolation`，页面通过 Preload 暴露的 `window.api` 访问主进程功能。聊天使用两种 IPC 消息：

| 通道                             | 方向                       | 内容                                                                                               |
| -------------------------------- | -------------------------- | -------------------------------------------------------------------------------------------------- |
| `chat`                           | 页面发起，主进程返回       | 请求携带用户问题和会话 ID。正常完成时返回 `reply` 和 `steps`，供页面展示最终答复和可展开的工具记录 |
| `chat-token`                     | 主进程推送到发起请求的页面 | 每次发送一段模型输出。页面先订阅再发请求，结束后解除订阅                                           |
| `cancel-chat`、`get-task-status` | 页面发起，主进程返回       | 按会话 ID 请求取消或查询任务状态                                                                   |

## 3. 模型 API 和 Agent 工作流

[模型配置](../src/main/infrastructure/model/model-config.ts)默认使用 `deepseek-chat` 和 `https://api.deepseek.com`。[模型客户端](../src/main/infrastructure/model/openai-compatible-client.ts)在主进程用 `fetch` 请求 OpenAI 兼容的 `/chat/completions`，把 `messages`、`tools`、`stream: true` 和取消信号交给请求。`messages` 包含系统提示、召回的知识、聊天历史和当前问题，`tools` 包含当前可用工具的名称、描述和参数结构。

[流式解析](../src/main/infrastructure/model/openai-stream.ts)用缓冲区拼接未读完的 SSE 行。`delta.content` 通过 `onToken` 回调逐段显示，`delta.tool_calls` 按索引拼接工具名和参数，解析完成后作为 `toolCalls` 交给工作流。

[`runAgent()`](../src/main/application/workflows/agent-workflow.ts)的主循环最多运行 **6 轮**。每轮按以下顺序处理：

1. `requestModelTurn()` 请求模型。如果模型直接回答，返回文本并结束。
2. `executeToolCalls()` 先处理 `activate-skill`，再并发调度其余工具。工具结果按原请求顺序写成 `role: 'tool'` 消息，通过 `tool_call_id` 对应模型发出的请求。
3. 仅发生 Skill 激活时，直接进入下一轮，把说明和新工具交给模型。执行普通工具后，`reflectOnToolResults()` 可以追加一次模型请求，提炼事实并判断是否还需要继续。
4. 信息不足时进入下一轮。信息足够时，`writeFinalAnswer()` 根据原问题和反思提炼出的事实生成最终回复。达到轮数上限时返回提示。

**一次模型轮次可以产生多个工具请求。** `ordinaryRequests` 只收录本轮需要执行的普通工具请求，已在前面处理的 `activate-skill` 会被筛除。贷款 Skill 的激活轮通常为 `0`，下一轮如果模型请求计算，通常为 `1`。日志中的「发现 7 个基础工具」记录的是 MCP 可提供的工具数量。

## 4. 工具执行与 MCP

模型在 `tool_calls` 里给出工具名和参数。[`executeTool()`](../src/main/application/workflows/agent-workflow.ts)负责把这些参数交给实际工具。

```text
executeTool(name, args)
├─ skillTools.get(name) 命中
│  └─ local.handler(args) 在 Electron 主进程执行 TypeScript 函数
└─ MCP 路由
   └─ McpHub.callTool() 查找工具所属服务
      └─ MiniMcpClient.callTool() 生成 tools/call JSON-RPC 请求
         ├─ StdioTransport.send() 写入本地 C++ 子进程的 stdin
         │  └─ C++ 服务分发请求，执行 handler，从 stdout 返回响应
         └─ HttpTransport.send() 向配置的远程服务发送 HTTP 请求
```

- [连接入口](../src/main/infrastructure/mcp/connect.ts)在首次需要时创建 `McpHub`，通过 stdio 启动本地 C++ MCP Server。设置 `MCP_REMOTE_URL` 后，额外注册远程 HTTP 客户端。
- [McpHub](../src/main/infrastructure/mcp/hub/mcp-hub.ts)通过 `tools/list` 汇总和缓存工具清单，按工具名转发 `tools/call`。[限流器](../src/main/infrastructure/mcp/hub/tool-limiter.ts)默认允许四个调用同时占用并发槽，也支持为指定工具配置速率限制。
- [客户端](../src/main/infrastructure/mcp/client/mini-mcp-client.ts)负责 JSON-RPC 编解码。[stdio 传输](../src/main/infrastructure/mcp/transport/stdio-transport.ts)负责逐行收发和匹配请求 ID。[HTTP 传输](../src/main/infrastructure/mcp/transport/http-transport.ts)处理 JSON 或含 `data` 的 SSE 响应。当前协议实现覆盖 `tools/list` 与 `tools/call`，接入要求初始化握手或会话管理的第三方服务时需要扩展客户端。
- [C++ 服务端入口](../src-tool/mcp-cpp/src/apps/mcp_server.cpp)装配内置工具和 stdio。[传输代码](../src-tool/mcp-cpp/src/transport/stdio_server.cpp)读取标准输入，[协议分发](../src-tool/mcp-cpp/src/protocol/mcp_server.cpp)调用[内置工具](../src-tool/mcp-cpp/src/tools/builtin_tools.cpp)，提供计算器、时间、素数统计、大文本传输、读文件、写文件和列出目录。新增工具后，重新编译并重启应用可刷新工具清单。
- [TypeScript stdio Server](../src/main/infrastructure/mcp/server/stdio-server.ts)供示例和性能对比使用。C++ 工程也有独立的 Windows 命名管道与共享内存版本，供 IPC 传输对比使用。

## 5. Skill 的加载、激活和执行

[Skill 加载器](../src/main/infrastructure/skills/skill-catalog.ts)在模块加载时读取 Markdown，从文件头解析 `name`、`description` 和 `tools`。工具名通过 `TOOL_REGISTRY` 关联 TypeScript 实现，正文保存在 `instructions` 中。

| 示例                                                                      | 文件头                            | 运行方式                                                                                                                                                              |
| ------------------------------------------------------------------------- | --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [会议纪要](../src/main/infrastructure/skills/builtins/meeting-summary.md) | `tools: []`                       | 激活后把 Markdown 正文交给模型，模型根据用户提供的内容整理会议纪要                                                                                                    |
| [贷款计算](../src/main/infrastructure/skills/builtins/loan-calculator.md) | `tools: [calculate-loan-payment]` | 激活后提供贷款业务说明和参数定义。模型发出计算请求，主进程执行 [`calculateLoanPayment.handler`](../src/main/infrastructure/skills/builtins/calculate-loan-payment.ts) |

初次请求只给模型看 Skill 的名称和简介，并提供统一入口 `activate-skill`。模型选择 Skill 后，`activateSkill()` 把正文作为工具结果回填，并把专属工具加入本次请求的 `skillTools` 和下一轮的模型工具清单。纯 Markdown Skill 可以只提供操作步骤和输出格式。需要固定算法或本地操作的 Skill 可以在 Markdown 中引用已注册的工具实现。

## 6. 会话、任务和知识库

| 模块                                                                | 存储位置                      | 保存和读取时机                                                                                           |
| ------------------------------------------------------------------- | ----------------------------- | -------------------------------------------------------------------------------------------------------- |
| [会话历史](../src/main/infrastructure/persistence/session-store.ts) | `userData/chat-sessions.json` | 按会话 ID 保存原始问答。追加消息后每个会话保留最近 20 条。页面切换会话时取历史，聊天时也将历史发给模型   |
| [长期知识](../src/main/infrastructure/rag/knowledge-store.ts)       | `userData/knowledge.json`     | 工具反思后保存提炼的事实，按文本去重，最多保留 200 条。新提问时按关键词命中数召回最多 5 条，写入系统提示 |
| [任务状态](../src/main/application/tasks/task-manager.ts)           | 主进程内存                    | 按会话 ID 记录最近的任务状态与时间。通过 `get-task-status` 查询，结束后释放该任务的取消控制器            |

长期知识的中文检索使用相邻两个字，英文和数字使用连续词元。知识在会话间共享，可跨应用重启恢复。这里实现的是「检索相关事实 → 加入模型上下文 → 生成回答」的文本检索流程，当前索引由 JSON 文件和关键词匹配组成。

任务从 `queued` 转到 `running`，最终记录为 `succeeded`、`failed` 或 `cancelled`。停止生成时，`TaskManager` 通过 `AbortController` 发出信号，模型请求、流式读取、工具等待和重试退避可以据此结束。当前工具超时针对主进程的等待，C++ 子进程中已经开始的计算仍按服务端自身逻辑运行。

[运行策略](../src/main/application/agent/agent-runtime.ts)将 MCP 工具单次等待设为 10 秒，最多重试 2 次。模型请求对可重试的网络错误、HTTP `429` 或 `5xx` 等错误最多重试 2 次。工具调用异常会转换成可回填给模型的错误文字，便于模型继续处理该轮结果。

## 7. 配置、构建和验证

- [应用配置](../src/main/infrastructure/config/app-config.ts)按候选目录查找 `app.config.default.json` 和 `app.config.local.json`，本地配置覆盖默认配置。开发时可在项目 `config/` 中填写 `mcpCppExe` 与 `deepseekApiKey`。模型地址和模型名也可以通过 `DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL` 配置。
- [Electron Vite 配置](../electron.vite.config.ts)编译主进程、Preload、页面、`worker.js` 和 TypeScript `stdio-server.js`。Worker 示例把斐波那契计算交给 Node.js 独立线程，并回传结果和耗时。工程也保留了主进程直接计算的 IPC 接口，用于观察事件循环的区别。
- [打包配置](../electron-builder.yml)将 C++ MCP Server 和 Skill Markdown 放入应用资源目录。打包版优先使用随包发布的 C++ 可执行文件。`npm run package:dir` 构建并校验解包目录，`npm run package:win` 生成 Windows 安装包。

Windows 开发环境使用 Node.js 22.12 或更高版本，以及 CMake 和 Visual Studio 2022 C++ 工具链。在项目根目录安装依赖并构建本地服务：

```powershell
npm install
npm run native:build
```

首次配置时，将 `config/app.config.default.json` 复制为 `config/app.config.local.json`，填写实际的 C++ 可执行文件路径和 DeepSeek API Key。本地配置由 Git 忽略。配置完成后运行：

```powershell
npm run mcp:cpp
npm run dev
```

`npm run mcp:cpp` 通过 TypeScript MCP 客户端验证本地工具发现和调用。`npm run bench` 使用同一个客户端比较 TypeScript 与 C++ 服务的计算耗时和端到端耗时。[联调示例说明](../examples/README.md)

### 从哪里下断点

1. 在 [`send()`](../src/renderer/src/chat/chat-controller.ts) 看输入文本和会话 ID，在 [`ipcMain.handle('chat', ...)`](../src/main/interfaces/ipc/register-ipc-handlers.ts) 验证 IPC 是否收到请求。
2. 在 [`requestModelTurn()`](../src/main/application/workflows/agent-workflow.ts) 看当前消息和工具清单，对照模型返回的 `content` 与 `toolCalls`。
3. 用「请调用 `calculator` 计算 6 × 7」验证 MCP 路径。先看 `executeTool()` 里的 `client.callTool()`，再追到 [C++ 的 `handle()`](../src-tool/mcp-cpp/src/protocol/mcp_server.cpp)。页面工具记录和 C++ 终端日志可以相互印证。
4. 点击桌面应用的「房贷示例」，再发送预填的问题。在 `activateSkill()` 查看技能名和 `skillTools`，接着观察模型是否请求 `calculate-loan-payment`。

如需从目录开始阅读源码，可接着看[工程结构与运行链路](architecture.md)。
