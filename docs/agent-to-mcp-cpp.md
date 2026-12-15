# Agent 调用本地 C++ MCP 工具的完整链路

以在 Electron 聊天框发送「请调用 calculator 计算 6 乘以 7，并告诉我结果」为例。DeepSeek 返回要调用的工具名和参数，Electron 主进程把调用转成 JSON-RPC 请求，`mcp-server.exe` 通过 stdio 接收请求，执行 C++ 函数并返回结果。

## 1. 时序图

按时间看一次 `calculator` 调用。工具发现和工具执行是两次不同的 JSON-RPC 操作。图中合并展示首次启动时的工具发现过程。已有缓存时，Agent 可以直接读取清单。

```mermaid
sequenceDiagram
    participant U as 页面与 Preload
    participant A as Electron 主进程里的 Agent
    participant H as McpHub
    participant T as MiniMcpClient 与 StdioTransport
    participant C as mcp-server.exe
    participant D as DeepSeek

    U->>A: ipcRenderer.invoke('chat', message, sessionId)
    A->>H: getMcpHub() 准备共享 Hub
    opt 首次创建 Hub
        H->>T: 注册本地客户端 local-cpp 并发现工具
        T->>C: spawn 启动进程
        C->>C: main 注册工具，开始读 stdin
        T->>C: stdin 写入 tools/list
        C-->>T: stdout 返回 result.tools
        T-->>H: 工具定义
        H->>H: 缓存清单并记录 calculator 所属服务
    end
    A->>H: prepareAgentRun() 调用 listTools()
    H-->>A: 工具定义和 inputSchema
    A->>D: chat/completions，发送 messages 和 tools
    D-->>A: SSE 返回 calculator 调用与参数
    A->>A: 拼接 tool_calls，解析 arguments
    A->>H: callTool({ name, arguments })
    H->>T: 按工具名转发给 local-cpp
    T->>C: stdin 写入 tools/call，一行 JSON
    C->>C: Server::handle → Server::callTool → calculator
    C-->>T: stdout 返回同一数字 id 和执行结果
    T-->>H: 取出 result
    H-->>A: MiniToolResult，包含文本 6 mul 7 = 42
    A->>A: 提取文本，按模型的 tool_call_id 追加 role=tool
    alt 反思后直接收尾
        A->>D: 反思请求，带上本轮工具结果
        D-->>A: 提炼事实，shouldContinue=false
        A->>D: 使用提炼的事实生成最终答复
    else 回到下一轮工作流
        A->>D: 发送含工具结果的对话，可能先经过反思
    end
    loop 每收到一个答复文本分片
        D-->>A: SSE 文本分片
        A-->>U: chat-token 流式事件
    end
    A-->>U: chat 返回 reply 和 steps
```

首次装配发生在 `connect.ts` 的 `getMcpHub()`。开发环境优先使用本机配置中的 `mcpCppExe`，安装版优先使用应用资源目录里的原生产物。构造 `StdioTransport` 时会启动子进程。Agent 的 `prepareAgentRun()` 再读取 Hub 的清单，将 MCP 的 `inputSchema` 转成模型工具的 `function.parameters`。所以即使模型直接回答，首次聊天也可能已经看到 `tools/list` 日志。

## 2. 代码调用树

从页面的 `send()` 往下读。同一级的节点按这次调用中的执行顺序排列，标注条件的节点只在命中该分支时执行。`⇢` 表示跨进程，由 IPC、子进程启动或管道数据触发。

```text
send()                                            [渲染进程]
└─ window.api.chat(text, sessionId)                 [Preload]
   └─ ipcRenderer.invoke('chat', ...)
      ⇢ 'chat' 处理回调                            [Electron 主进程]
         └─ TaskManager.run() 执行任务回调
            ├─ getMcpHub()                         [首次创建时执行以下步骤]
            │  ├─ resolveCppExecutable()
            │  ├─ new StdioTransport(...)
            │  │  └─ spawn(cppExe, ...)
            │  │     ⇢ main()                      [C++ 子进程]
            │  │        ├─ registerBuiltinTools()
            │  │        └─ runStdioServer()          进入 stdin 读取循环
            │  ├─ McpHub.registerServer('local-cpp', client)
            │  └─ McpHub.refreshTools()
            │     └─ McpHub.listTools()
            │        └─ MiniMcpClient.listTools()
            │           └─ request('tools/list')    [客户端缓存未命中]
            │              └─ StdioTransport.send()
            └─ runAgent()
               ├─ prepareAgentRun()
               │  └─ McpHub.listTools()             读取工具清单
               ├─ requestModelTurn()
               │  └─ callDeepSeekWithRetry()
               │     └─ callDeepSeek()
               │        ├─ requestDeepSeekStream()   发送问题和工具定义
               │        └─ readOpenAIStream()        拼接 toolCalls
               ├─ executeToolCalls()               [模型返回工具调用]
               │  ├─ activateSkill()                [工具名为 activate-skill]
               │  ├─ executeToolWithLog()           [普通工具，如 calculator]
               │  │  └─ executeTool()
               │  │     ├─ local.handler(args)      [命中 Skill 本地工具]
               │  │     └─ McpHub.callTool()         [走 MCP，路由到 local-cpp]
               │  │        └─ MiniMcpClient.callTool()
               │  │           └─ request('tools/call')
               │  │              └─ StdioTransport.send()
               │  │                 └─ child.stdin.write(...)
               │  │                    ⇢ runStdioServer() 读到请求行 [C++]
               │  │                       └─ Server::handle()
               │  │                          └─ Server::callTool()
               │  │                             └─ tool.handler(args) → calculator()
               │  └─ 将各工具的结果写入 state.messages，消息角色为 tool
               ├─ reflectOnToolResults()            [已开启反思且本轮有普通工具调用]
               └─ writeFinalAnswer()                [反思确认信息足够]
```

已有 Hub 时，`getMcpHub()` 直接返回实例。树中展开的是首次装配时的工具发现路径。工具执行阶段的 `runStdioServer()` 已在运行，收到新的 stdin 数据后继续处理请求。

C++ 写出响应后，以下回调在 Electron 主进程中接续执行。

```text
C++ stdout 写出一行响应
⇢ child.stdout 的 data 事件
   └─ StdioTransport.onData(chunk)
      └─ pending.get(id) 对应的 resolve(line)
         └─ MiniMcpClient.request() 恢复执行，返回 result
            └─ 结果经 McpHub.callTool() 回到 executeTool()
```

## 3. 一次调用怎样跨过两层协议

**模型 → Agent**。模型在 SSE 分片中返回 `tool_calls`。`readOpenAIStream()` 按工具索引拼接名称和参数，下面是一条合并后的调用。模型的 `function.arguments` 是 JSON 字符串，Agent 在 `executeToolCalls()` 里将它解析成对象。

```json
{
  "id": "call_example",
  "type": "function",
  "function": {
    "name": "calculator",
    "arguments": "{\"a\":6,\"b\":7,\"op\":\"mul\"}"
  }
}
```

**Agent → C++**。如果工具名未命中本次提问的 `skillTools`，`executeTool()` 就调用 `client.callTool()`。聊天入口传入的 `client` 实际上是 `McpHub`。Hub 查到 `calculator` 属于 `local-cpp` 后，把请求交给该服务的 `MiniMcpClient`。客户端生成自增的数字 ID，以下用 `3` 举例。

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": { "name": "calculator", "arguments": { "a": 6, "b": 7, "op": "mul" } }
}
```

实际写入点是 `StdioTransport.send()` 的 `this.child.stdin.write(jsonStr + '\n')`。它先把待完成的请求按 `id` 放入 `pending`，再写入子进程的 stdin。C++ 在 `runStdioServer()` 中用 `std::getline(std::cin, line)` 读一行，交给 `Server::handle()`，最后由 `Server::callTool()` 找到并执行 `calculator()`。

**C++ → Agent → 模型**。C++ 将响应写入 stdout，附上换行并立即刷新。服务端日志写入 stderr。TypeScript 的 `onData()` 拼出完整一行，通过数字 `id` 找到 `pending` 里的请求，`MiniMcpClient` 再取出 `result`。

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "result": { "content": [{ "type": "text", "text": "6 mul 7 = 42" }], "isError": false }
}
```

Agent 将 `result.content` 转成文本，追加一条与原模型调用配对的消息。

```json
{
  "role": "tool",
  "tool_call_id": "call_example",
  "content": "6 mul 7 = 42"
}
```

`call_example` 用于把工具结果配回模型的调用，数字 `3` 用于配对 Electron 与 C++ 的请求和响应。普通下一轮会把 `role: "tool"` 消息随对话发回模型。如果反思判断信息已经足够，`writeFinalAnswer()` 使用反思提炼出的事实发起独立的收尾请求。

## 4. 调试时按这几个位置追

开发版配置好 `mcpCppExe` 和 `deepseekApiKey` 后，用 VS Code 的 `Debug Main Process` 启动，再发送本文开头的计算器问题。需要单独验证 TypeScript 到 C++ 的通信时，可在项目根目录运行 `npm run mcp:cpp`，它直接使用同一套 `MiniMcpClient` 和 `StdioTransport`。

| 顺序 | 断点                                                   | 需要观察的内容                                                                                                                                                                                                                   |
| ---- | ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1    | `ipcMain.handle('chat')` 中的 `getMcpHub()`            | 确认可执行文件路径和传给 `runAgent()` 的 Hub。[IPC 入口](../src/main/interfaces/ipc/register-ipc-handlers.ts#L51) · [连接装配](../src/main/infrastructure/mcp/connect.ts#L40)                                                    |
| 2    | `runAgent()` 中 `requestModelTurn()` 返回之后          | 查看 `completion.toolCalls` 是否包含 `calculator`。[Agent 主循环](../src/main/application/workflows/agent-workflow.ts#L108)                                                                                                      |
| 3    | `executeTool()` 中的 `client.callTool()`               | 查看 `name`、`args` 和 `skillTools.get(name)`。Skill 命中会转到本地处理函数。[工具分流](../src/main/application/workflows/agent-workflow.ts#L384)                                                                                |
| 4    | `McpHub.callTool()` 和 `StdioTransport.send()`         | 查看 `owner` 是否为 `local-cpp`，再核对 `jsonStr` 和 `pending` 中的数字 ID。[Hub 路由](../src/main/infrastructure/mcp/hub/mcp-hub.ts#L76) · [写入 stdin](../src/main/infrastructure/mcp/transport/stdio-transport.ts#L54)        |
| 5    | `Server::callTool()` 和 `calculator()`                 | 使用原生调试器附加到 Electron 启动的 C++ 子进程后，查看参数和 `tool.handler(args)` 的返回值。[C++ 分发](../src-tool/mcp-cpp/src/protocol/mcp_server.cpp#L58) · [计算器实现](../src-tool/mcp-cpp/src/tools/builtin_tools.cpp#L17) |
| 6    | `StdioTransport.onData()` 和追加 `role: 'tool'` 的位置 | 先看响应数字 ID 是否匹配，再看结果是否放到了对应的模型调用 ID 下。[读取 stdout](../src/main/infrastructure/mcp/transport/stdio-transport.ts#L29) · [工具结果入栈](../src/main/application/workflows/agent-workflow.ts#L272)      |

已有 `tools/list` 日志但没进入 C++ 的 `calculator()` 时，先检查 `completion.toolCalls`。如果本轮只有 `activate-skill`，会在 Agent 内加载技能说明和专属工具，`ordinaryRequests.length` 为 0。它表示**本轮模型请求中排除技能激活后的调用数量**，与 MCP 发现了多少工具无关。若已进入 Hub，继续查看工具归属。配置了远程服务时，同名工具的路由可被后遍历的服务覆盖。

C++ 断点请附加到当前被 Electron 启动的那个 `mcp-server.exe`，并使用带调试符号的构建。构建方式见 [C++ MCP Server README](../src-tool/mcp-cpp/README.md)。
