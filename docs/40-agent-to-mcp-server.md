# 本地 MCP 与 C++ 调用链

以「请用 `calculator` 计算 6 × 7」为例。Python 先发现 C++ 工具，把名称和参数结构交给模型。模型请求 `calculator` 时，Python 才发送具体的乘法参数。

## C++ 程序从哪里启动

Electron 启动 Python 时传入宿主目录。开发版用 `AGENT_PROJECT_DIR`，安装版用 `AGENT_RESOURCES_DIR`。`ToolHub` 初始化时调用 `resolve_mcp_server()` 选出可执行文件，`StdioTransport` 在首次发现本地工具时启动它。后续请求复用子进程。 [server_path.py](../python/desktop_agent/tools/mcp/server_path.py) · [transports.py](../python/desktop_agent/tools/mcp/transports.py)

| 场景            | 查找顺序                                                                     |
| --------------- | ---------------------------------------------------------------------------- |
| 开发版          | `MCP_CPP_EXE` → 本地配置的 `mcpCppExe` → C++ 构建目录 → `.packaging/native/` |
| 安装版          | 随包的 `resources/native/` → `MCP_CPP_EXE` → 本地配置的 `mcpCppExe`          |
| 单独运行 Python | 可用 `MCP_SERVER_PATH` 直接指定可执行文件的绝对路径                          |

开发版 C++ 工程默认在 `native/mcp-server/`，`MCP_CPP_PROJECT_DIR` 可覆盖。可执行文件不可用时，Agent 仍可使用普通聊天、内置 Skill 和已配置的远程工具。 [本机编译方式](../native/mcp-server/README.md)

## 工具发现与执行时序

```mermaid
sequenceDiagram
    participant A as Python Agent
    participant M as McpClient
    participant C as C++ mcp-server
    participant D as DeepSeek
    opt 目录未缓存或已到期
        A->>M: discover
        M->>C: stdin · tools/list
        C-->>M: stdout · name、description、inputSchema
    end
    A->>D: 问题与可用工具
    D-->>A: tool_calls 请求 calculator
    A->>M: call("calculator", args)
    M->>C: stdin · tools/call
    C->>C: Server.handle → callTool → calculator
    C-->>M: stdout · 6 mul 7 = 42
    M-->>A: 结果文本
    A->>D: 按 tool_call_id 提交结果
```

## 代码调用树

```text
Python
├─ ToolHub.open_session
│  └─ McpClient.discover → _request("tools/list")
│     └─ StdioTransport.exchange → _start → create_subprocess_exec
└─ ToolSession._execute_one
   └─ McpClient.call → _request("tools/call")
      └─ StdioTransport.exchange → child.stdin.write(...)
         └─ C++ runStdioServer → std::getline(std::cin, line)
            └─ Server::handle
               ├─ tools/list → Server::listTools
               └─ tools/call → Server::callTool → tool.handler(args)
         ⇠ child.stdout.readline() ← C++ std::cout + flush
```

工具定义在 `McpClient._schemas()` 中转换成模型所需的 `parameters`。调试工具列表可在 `discover()` 下断点，核对实际请求可看 `exchange()`。进入 C++ 后，在 `Server::callTool()` 检查工具名和参数。 [client.py](../python/desktop_agent/tools/mcp/client.py) · [stdio_server.cpp](../native/mcp-server/src/transport/stdio_server.cpp) · [mcp_server.cpp](../native/mcp-server/src/protocol/mcp_server.cpp)

## stdio 消息和编号

Python 与 C++ 使用 JSON-RPC，每行一条。下面两次请求按顺序发出，第二条等待第一条返回工具定义后再执行。

```jsonl
{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"calculator","arguments":{"a":6,"b":7,"op":"mul"}}}
```

乘法响应如下。

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": { "content": [{ "type": "text", "text": "6 mul 7 = 42" }], "isError": false }
}
```

| 通信边界           | 编号               | 用途                                         |
| ------------------ | ------------------ | -------------------------------------------- |
| Electron 与 Python | `requestId`        | 关联整次聊天或知识库操作、实时事件和取消命令 |
| Python 与模型      | `tool_calls[].id`  | 让 `ToolMessage.tool_call_id` 对应原工具请求 |
| Python 与 C++      | JSON-RPC 数字 `id` | 匹配一次 `tools/list` 或 `tools/call` 的响应 |

Electron 与 Python 有另一对独立管道，报文格式见 [Agent stdio 消息](20-agent-workflow.md#electron-与-python-的-stdio-消息)。

## 缓存、取消和远程工具

- **发现与并发。** 工具目录缓存 60 秒，每次发现总时限 5 秒。工具层最多同时处理四次调用。同一 C++ 管道用互斥锁串行等待响应。
- **超时与重试。** 单次 MCP 请求的传输时限为 10 秒。发现操作以及已知本地只读工具遇到临时故障时最多重试两次。远程调用与本地写入可能有副作用，故障后直接返回。
- **本地取消。** 取消占用管道的请求时，Python 终止 C++ 子进程，下次调用时重新启动。客户端文件工具通过 `MCP_FILES_ROOT` 限制在工作目录内，已经落盘的文件修改会保留。
- **远程适配。** 远端接收 HTTP POST 的 `tools/list` 和 `tools/call`，可返回 JSON 或 SSE。对接要求完整初始化握手的 MCP 服务时，需要扩展协议适配器。配置入口见 [远程 MCP 接入](80-deployment.md#远程-mcp-接入)。

`npm run mcp:cpp` 可直接验证工具列表和计算结果。修改 C++ 工具后重新编译并重启客户端，观察「执行过程」中是否发现并调用新工具。命名管道和共享内存属于原生基准实验。 [测试与基准](../examples/README.md#mcp-联调与基准)
