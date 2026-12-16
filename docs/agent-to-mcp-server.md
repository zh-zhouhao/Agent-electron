# Agent 调用本地 C++ MCP 工具的完整链路

以“请调用 calculator 计算 6 × 7”为例。模型负责返回工具名和参数，Python 决定把请求交给哪个服务，C++ 执行乘法。普通聊天和贷款函数不需要经过 C++ 计算器。

## 1. 时序图

```mermaid
sequenceDiagram
    participant U as 聊天窗口
    participant E as Electron 主进程
    participant A as Python Agent
    participant H as ToolHub 与 McpClient
    participant C as C++ mcp-server
    participant L as DeepSeek
    U->>E: chat
    E->>A: stdio 发出 chat 命令
    A->>H: open_session
    opt 首次连接或目录缓存到期
        H->>C: stdio tools/list
        C-->>H: name、description、inputSchema
    end
    H-->>A: 当前函数清单
    A->>L: 提问，附带 tools
    L-->>A: 流式 tool_calls，请求 calculator
    A->>H: ToolSession.execute
    H->>C: tools/call，传入 a、b、op
    C->>C: Server.handle → callTool → calculator
    C-->>H: 6 mul 7 = 42
    H-->>A: 已配对的工具结果
    A-->>E: step，工具名称与结果
    E-->>U: 更新执行过程
    A->>L: 反思或下一轮请求
    L-->>A: 生成最终答复
    A-->>E: token / done
    E-->>U: 流式正文和最终答复
```

## 2. 代码调用树

```text
Electron · ChatService.askAgent → AgentProcess.chat → request
├─ 首次启动 · agentLaunchOptions → 传入资源根目录或开发根目录及可选的路径覆盖项
│  └─ Python · ToolHub.__init__ → resolve_mcp_server → 注册 StdioTransport
└─ 写入 chat 请求 → Python StdioServer.dispatch
   └─ python/desktop_agent/workflow/graph.py · Agent.run
      ├─ tools/hub.py · ToolHub.open_session
      │  └─ tools/mcp/client.py · McpClient.discover → _request("tools/list")
      │     └─ tools/mcp/transports.py · StdioTransport.exchange
      │        ├─ _start → asyncio.create_subprocess_exec(mcp-server)
      │        └─ child.stdin.write → child.stdout.readline → 返回工具清单
      ├─ workflow/nodes.py · ask → DeepSeekModel.complete
      │  └─ ChatDeepSeek.bind_tools → astream → 收集 tool_calls
      └─ workflow/nodes.py · execute
         └─ tools/session.py · ToolSession.execute → _execute_one
            └─ McpClient.call → _request("tools/call")
               └─ StdioTransport.exchange → 写入 C++ 子进程的 stdin
                  └─ native/mcp-server/src
                     ├─ apps/stdio_server_main.cpp · main → registerBuiltinTools
                     └─ transport/stdio_server.cpp · runStdioServer
                        ├─ std::getline(std::cin, line)
                        ├─ protocol/mcp_server.cpp · Server::handle
                        │  ├─ listTools → 返回函数描述
                        │  └─ callTool → tool.handler(args)
                        │     └─ tools/builtin_tools.cpp · calculator
                        └─ std::cout → flush → Python 读取一行
```

## 3. 三个编号分别有什么用

| 边界              | 编号               | 作用                                             |
| ----------------- | ------------------ | ------------------------------------------------ |
| Electron ↔ Python | `requestId`        | 定位整次提问或一次文档管理操作，可按 ID 取消     |
| Python ↔ 模型     | `tool_calls[].id`  | 将 `ToolMessage.tool_call_id` 配回具体的模型请求 |
| Python ↔ C++      | JSON-RPC 数字 `id` | 一问一答匹配工具列表或一次工具调用               |

Python 写到 C++ 标准输入的两行消息示例如下。两条消息之间要先等待工具发现结果。

```jsonl
{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"calculator","arguments":{"a":6,"b":7,"op":"mul"}}}
```

C++ 将第二条消息的响应写回标准输出。

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": { "content": [{ "type": "text", "text": "6 mul 7 = 42" }], "isError": false }
}
```

两条 stdio 链路都有自己的 stdin、stdout 与消息格式。C++ 只需要理解 JSON-RPC。它不处理聊天历史、模型密钥或 Skill 目录。

## 4. 调试、扩展与可靠性

Electron 通过 `AGENT_RESOURCES_DIR` 或 `AGENT_PROJECT_DIR` 交给 Python 当前运行方式的根目录。[server_path.py](../python/desktop_agent/tools/mcp/server_path.py) 负责候选路径的优先级。安装版先查资源目录下的 `native/`，开发版先查配置的路径，再查 C++ 构建目录与 `.packaging/native/`。单独启动 Python 时也可以用 `MCP_SERVER_PATH` 指定可执行文件的绝对路径。

1. 先用 `npm run native:build` 生成 C++ 程序。进入聊天后看“发现的基础工具”是否包含 `calculator`。只有模型返回对应调用时，才会执行 `_execute_one`。
2. 在 [client.py](../python/desktop_agent/tools/mcp/client.py) 的 `discover` 查看工具描述，在 [transports.py](../python/desktop_agent/tools/mcp/transports.py) 查看发出的 JSON 行。使用 C++ 调试器附加到 `mcp-server.exe`，在 `Server::callTool` 打断点。
3. 在 C++ 注册新函数后重新编译并重启客户端，确认 `tools/list` 返回新名称、描述和参数。模型可根据这些信息选择调用。重启可以让进程加载新二进制文件，目录缓存本身有效期为 60 秒。
4. 同一条 C++ 管道使用互斥锁，避免并发读取错配响应。整个工具层有四个并发名额。发现工具最多等待 5 秒，单次调用最多等待 10 秒。临时故障只对发现操作和已知的本地只读工具最多重试两次。
5. 本地执行中取消会终止正在占用该管道的子进程，下次调用重建。文件访问受 Python 工作目录限制。独立运行 C++ 程序没有这层限制。
6. 远程服务用 `MCP_REMOTE_URL` 和可选 `MCP_REMOTE_TOKEN`。HTTP POST 发送同样的 JSON-RPC 请求，接收 JSON 或 SSE。当前支持 `tools/list` 和 `tools/call`，需要完整初始化握手的 MCP 服务仍要增加协议适配。Windows 命名管道和共享内存仅用于独立基准。

详见 [C++ 工程与基准](../native/mcp-server/README.md) 和 [部署手册](deployment.md)。
