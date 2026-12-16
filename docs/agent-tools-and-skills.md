# Agent 的工具调用与 Skill 激活链路

这个工程里，DeepSeek 通过 Function Calling 返回工具名和参数，Electron 主进程中的 Agent 决定从哪里执行。本文用 `calculator` 和桌面应用的「房贷示例」分别追踪工具调用和 Skill 激活。

| 模型请求的名称                             | Agent 的处理入口                                     | 执行结果                               |
| ------------------------------------------ | ---------------------------------------------------- | -------------------------------------- |
| `calculator`                               | `executeTool()` 走 MCP，`McpHub` 路由到本地 C++ 服务 | 返回算式和结果                         |
| `activate-skill`，参数为 `loan-calculator` | `activateSkill()` 从 Skill 目录取定义                | 返回 Markdown 操作说明，并开放专属工具 |
| `loan-calculator`                          | `executeTool()` 从已激活的工具中找到本地处理函数     | 返回月供、还款总额和总利息             |

## 1. 模型什么时候看到可调用的工具

1. 主进程把 `McpHub` 传给 `runAgent()`。`prepareAgentRun()` 调用 `client.listTools()`，将工具名、描述和 `inputSchema` 转成 DeepSeek 请求中的 `tools` 列表。
2. 同时，`buildSkillCatalog()` 把 Skill 的**名称和简介**放进系统提示，`prepareAgentRun()` 把统一的 `activate-skill` 定义加入 `tools`。本次提问的 `state.skillTools` 此时为空。
3. `requestModelTurn()` 将 `state.messages` 和 `state.modelTools` 发给 DeepSeek。模型直接返回文字时，`runAgent()` 结束本次提问。模型返回 `tool_calls` 时，`runAgent()` 进入 `executeToolCalls()`。

源码入口见 [`prepareAgentRun()`](../src/main/application/workflows/agent-workflow.ts#L149) 和 [`requestModelTurn()`](../src/main/application/workflows/agent-workflow.ts#L207)。

## 2. 普通工具调用

在聊天框发送「请调用 `calculator` 计算 6 乘以 7」。以下以模型选择 `calculator`、工具路由到本地 C++ 服务为例。

### 时序图

```mermaid
sequenceDiagram
    participant A as Electron 主进程 · Agent
    participant D as DeepSeek
    participant H as McpHub
    participant C as 本地 C++ MCP Server

    A->>H: listTools() 取得工具定义
    H-->>A: 工具名、描述、inputSchema
    A->>D: 发送问题和 tools
    D-->>A: tool_calls 请求 calculator
    A->>A: 记录原始调用，解析 arguments
    A->>A: executeTool() 查找 skillTools，未命中
    A->>H: callTool(calculator, args)
    H->>C: 经 MiniMcpClient 和 stdio 发送 tools/call
    C->>C: 执行 calculator()
    C-->>H: 返回计算结果 6 mul 7 = 42
    H-->>A: 返回 MiniToolResult
    A->>A: 转为文本并追加配对的 role=tool 消息
    opt 启用反思且本轮有普通工具调用
        A->>D: 提交本轮工具结果进行反思
        D-->>A: 返回提炼的事实和 shouldContinue
    end
    alt 回到下一轮
        A->>D: 发送包含工具结果的对话
    else 反思认为信息足够
        A->>D: 根据提炼出的事实请求最终答复
    end
    D-->>A: 返回模型文字或下一次工具指令
```

### 代码调用树

```text
runAgent()
├─ prepareAgentRun() → client.listTools()
├─ requestModelTurn() → callDeepSeekWithRetry()
└─ executeToolCalls()                              [模型返回 tool_calls]
   ├─ safeParseArgs()                              解析每条调用的参数
   ├─ Promise.all(ordinaryRequests.map(...))
   │  └─ executeToolWithLog()
   │     └─ executeTool()
   │        ├─ skillTools.get("calculator")        查找已激活的专属工具
   │        ├─ withRetry()                         发起 MCP 调用并等待结果
   │        │  └─ McpHub.callTool()
   │        │     └─ MiniMcpClient.callTool()
   │        │        └─ request("tools/call")
   │        │           └─ StdioTransport.send() → child.stdin.write(...)
   │        │              ⇢ runStdioServer() 从 stdin 读到请求 [C++]
   │        │                 └─ Server::handle()
   │        │                    └─ Server::callTool() → calculator()
   │        └─ toolResultToText()                   合并 MCP 返回的文本
   └─ state.messages.push(...)                     用 tool_call_id 回填工具结果
```

`⇢` 表示通过 stdio 跨进程传递。Agent 先保留模型原来的 `assistant.tool_calls`，再把结果按原调用顺序追加为 `role: "tool"` 消息。`tool_call_id` 用于配对模型的那条调用。stdio 收发和 MCP 数字请求 ID 见 [Agent 调用本地 C++ MCP 工具](agent-to-mcp-cpp.md)。

## 3. Skill 从加载到激活，再到调用本地工具

应用加载 [`skill-catalog.ts`](../src/main/infrastructure/skills/skill-catalog.ts) 时，`loadSkills()` 读取 Markdown，解析文件头中的 `name`、`description` 和 `tools`，并用 `TOOL_REGISTRY` 绑定本地处理函数。激活时，`getSkill()` 从已经加载的 `SKILLS` 中查找定义。

[`loan-calculator.md`](../src/main/infrastructure/skills/builtins/loan-calculator.md) 声明 `tools: [loan-calculator]`，正文写明需要收集本金、年利率和期限。激活时，模型调用 `activate-skill`，把 `loan-calculator` 放在参数 `name` 中。计算时，模型把 `loan-calculator` 放在 `function.name` 中，由 [`loanCalculatorTool.handler`](../src/main/infrastructure/skills/builtins/loan-calculator.ts) 执行。

### 时序图

下面按桌面「房贷示例」的典型两轮工具调用展示。模型首轮请求激活，拿到说明和新工具后，下一轮再请求计算。

```mermaid
sequenceDiagram
    participant A as Electron 主进程 · Agent
    participant D as DeepSeek
    participant S as Skill 目录
    participant L as 本地贷款计算函数

    Note over A,S: 启动时已加载 Markdown 并绑定工具
    A->>D: 第 1 轮发送用户问题、Skill 简介和 activate-skill
    D-->>A: tool_calls 请求 activate-skill，name 为 loan-calculator
    A->>S: activateSkill() 调用 getSkill(loan-calculator)
    S-->>A: 返回 Markdown 正文和已绑定的工具
    A->>A: 将贷款工具注册到 skillTools 和 modelTools
    A->>A: 用激活调用的 ID 回填 Markdown 说明
    A->>D: 第 2 轮发送说明和 loan-calculator 的定义
    D-->>A: tool_calls 请求 loan-calculator，携带贷款参数
    A->>A: executeTool() 在 skillTools 中命中本地工具
    A->>L: 调用 loanCalculatorTool.handler(args)
    L-->>A: 月供、还款总额和总利息
    A->>A: 用计算调用的 ID 回填本地结果
    A->>D: 继续使用计算结果生成答复
```

### 代码调用树

```text
runAgent()                                         [同一次用户提问]
├─ prepareAgentRun()
│  └─ buildSkillCatalog()                          取 Skill 的名称和简介
├─ 第 1 轮执行 activate-skill
│  ├─ requestModelTurn()
│  └─ executeToolCalls()
│     ├─ safeParseArgs()                           得到 name = "loan-calculator"
│     ├─ activateSkill()
│     │  ├─ getSkill("loan-calculator")             查找已加载的定义
│     │  ├─ skillTools.set(...)                     注册本地工具实现
│     │  ├─ modelTools.push(...)                    添加模型可见的工具定义
│     │  └─ 返回 Markdown 操作说明
│     └─ state.messages.push(...)                  回填激活结果
└─ 第 2 轮执行 loan-calculator
   ├─ requestModelTurn()                           发送说明、历史和新工具定义
   └─ executeToolCalls()
      ├─ safeParseArgs()                           得到本金、年利率和期限
      ├─ executeToolWithLog()
      │  └─ executeTool()
      │     ├─ skillTools.get("loan-calculator")
      │     └─ local.handler(args) → loanCalculatorTool.handler(args)
      └─ state.messages.push(...)                  回填计算结果
```

模型第一轮只发 `activate-skill` 时，`ordinaryRequests.length` 为 `0`，Agent 激活技能后直接进入下一轮。模型第二轮发出 `loan-calculator` 时，这条请求才进入 `ordinaryRequests` 和 `executeToolWithLog()`。如果同一轮已返回两条指令，代码先串行处理所有激活，再执行本轮的普通工具。

[会议纪要 Skill](../src/main/infrastructure/skills/builtins/meeting-summary.md) 的 `tools: []` 只开放 Markdown 操作说明。下一轮模型可以根据说明直接整理会议记录，或在记录缺失时请用户补充。

## 4. 调试时先看这几个值

| 断点                                                                                    | 观察什么                                                                                                         |
| --------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| [`requestModelTurn()` 返回后](../src/main/application/workflows/agent-workflow.ts#L109) | `completion.toolCalls` 是否有元素，函数名和参数是什么。                                                          |
| [`activateSkill()`](../src/main/application/workflows/agent-workflow.ts#L431)           | `args.name` 是否为 `loan-calculator`，激活后 `skillTools` 是否新增了 `loan-calculator`。                         |
| [`ordinaryRequests`](../src/main/application/workflows/agent-workflow.ts#L261)          | 当前轮有几个排除 `activate-skill` 后的调用。日志里的「发现 7 个基础工具」来自 MCP 工具清单，表示可供选择的数量。 |
| [`executeTool()`](../src/main/application/workflows/agent-workflow.ts#L384)             | `skillTools.get(name)` 命中后走本地处理函数，否则调用 `client.callTool()`。                                      |
| [`reflectOnToolResults()`](../src/main/application/workflows/agent-workflow.ts#L284)    | 在工具执行完成后决定下一步。`shouldContinue = false` 会调用 `writeFinalAnswer()` 生成答复。                      |

在桌面应用点击「房贷示例」并发送后，展开「工具调用过程」。「已加载技能『loan-calculator』的 1 个工具」表示激活成功。「调用工具 loan-calculator」及其金额结果表示本地计算已执行。
