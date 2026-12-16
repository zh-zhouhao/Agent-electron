# C++ MCP Server

## 1. 工程背景

Electron 将聊天交给本地 Python Agent。模型通过工具调用请求提供名称和参数，Python 的 `McpClient` 通过 `StdioTransport` 启动 `mcp-server`，使用 JSON-RPC 交换工具清单和执行结果。查看 [Agent 到 C++ 调用链](../../docs/40-agent-to-mcp-server.md) 了解完整流程。

工程还提供一套 Windows 命名管道加共享内存的实现，用同一份协议和工具代码比较两种传输的开销。桌面 Agent 当前通过 stdio 使用本地 C++ Server。Python 将文件工具限制在 `MCP_FILES_ROOT` 下，单独运行 C++ 程序时需自行控制可访问的文件范围。

## 2. 目录结构

```text
mcp-server/
├── CMakeLists.txt                        # 定义静态库、可执行程序和输出位置
├── CMakePresets.json                     # Visual Studio 2022 x64 构建预设
├── third_party/nlohmann/json.hpp         # 第三方 JSON 解析与序列化
├── src/
│   ├── apps/                             # 三个 main() 入口
│   │   ├── stdio_server_main.cpp         # 桌面 Agent 使用的 stdio 入口
│   │   ├── windows_ipc_server_main.cpp   # Windows IPC 入口
│   │   └── transport_benchmark_main.cpp  # 传输基准测试入口
│   ├── protocol/
│   │   └── mcp_server.{h,cpp}            # 工具注册、JSON-RPC 分发与响应封装
│   ├── tools/
│   │   └── builtin_tools.{h,cpp}         # 七个工具的定义、注册与执行
│   ├── transport/
│   │   ├── server_transport.h            # 两种服务端的传输入口
│   │   ├── stdio_server.cpp              # stdin/stdout 逐行收发
│   │   ├── windows_ipc_server.cpp        # Windows 命名管道与共享内存服务端
│   │   ├── windows_ipc_protocol.h        # Windows IPC 的控制消息与容量定义
│   │   └── windows_clients.{h,cpp}       # 基准程序使用的两种 C++ 客户端
│   └── benchmark/
│       └── transport_benchmark.{h,cpp}   # 校验工具清单并测量延迟、吞吐与大响应
└── tests/
    ├── stdio-client.js                   # 测试脚本共用的子进程收发代码
    ├── stdio-smoke.js                    # 工具发现、执行与错误响应验证
    └── prime-count-diagnostic.js         # 素数结果和中文字符编码诊断
```

阅读服务端源码时，从 [stdio 程序入口](src/apps/stdio_server_main.cpp) 进入，再沿着 [stdio 收发](src/transport/stdio_server.cpp)、[协议分发](src/protocol/mcp_server.cpp)、[工具实现](src/tools/builtin_tools.cpp) 往下看。两种服务端共用的协议和工具编译成 `mcp-core` 静态库。

## 3. 构建方式

在 Windows 上安装 CMake、Visual Studio 2022 C++ 工具链。运行 JS 验证脚本还需要 Node.js。从 `electron-app/native/mcp-server` 执行以下命令。

```powershell
cmake --preset windows-vs2022
cmake --build --preset windows-release
```

| 可执行文件           | 默认输出路径                                  | 用途                                   |
| -------------------- | --------------------------------------------- | -------------------------------------- |
| `mcp-server.exe`     | `build/exe/mcp-server/mcp-server.exe`         | Python 启动的 stdio 工具服务           |
| `mcp-server-ipc.exe` | `build/exe/mcp-server-ipc/mcp-server-ipc.exe` | 命名管道和共享内存服务，由基准程序启动 |
| `mcp-client-ipc.exe` | `build/exe/mcp-client-ipc/mcp-client-ipc.exe` | 启动两个服务，比较传输性能             |

如果 Electron 正在使用默认目录中的程序，Windows 可能会锁定该 EXE。可以另建输出目录完成编译和验证。

```powershell
cmake --preset windows-vs2022 -B build-verify
cmake --build build-verify --config Release
```

macOS 和 Linux 可使用本机 C++17 工具链构建 `mcp-server`。另两个目标使用 Win32 接口，只在 Windows 下生成。

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --target mcp-server
```

## 4. 测试验证

### 独立验证 C++ 服务

在 `mcp-server` 目录运行。

```powershell
node tests/stdio-smoke.js
node tests/prime-count-diagnostic.js
```

- `stdio-smoke.js` 启动 C++ 服务并发送 JSON-RPC 请求，验证七个工具、工具错误和协议错误。文件工具使用临时目录验证 UTF-8 内容的读写和目录枚举。
- `prime-count-diagnostic.js` 检查 1000 以内有 168 个素数，并打印「耗时毫秒」附近的字符和 Unicode 码点，可用于排查中文编码。

如果产物在 `build-verify`，可用环境变量指定本次测试的 EXE。

```powershell
$env:MCP_CPP_EXE = (Resolve-Path 'build-verify/exe/mcp-server/mcp-server.exe').Path
node tests/stdio-smoke.js
node tests/prime-count-diagnostic.js
Remove-Item Env:MCP_CPP_EXE
```

### 使用 Electron 工程的 TypeScript 客户端联调

从仓库根目录执行以下命令，脚本自动查找刚编译的服务。若需指定另一份程序，设置 `MCP_CPP_EXE` 或在 `config/app.config.local.json` 中填写 `mcpCppExe`。独立脚本使用 `examples/mcp/support` 内的 `MiniMcpClient` 和 `StdioTransport`，读取工具清单并调用计算器、素数统计和系统时间工具。

```powershell
npm run mcp:cpp
```

### 执行两种传输的性能对比

从 `mcp-server` 进入基准程序的输出目录再运行。使用独立构建目录时，将命令中的 `build` 改为 `build-verify`。

```powershell
Push-Location build/exe/mcp-client-ipc
.\mcp-client-ipc.exe
Pop-Location
```

基准程序会自行启动两个服务，核对 `tools/list` 返回的工具定义，并在计时前验证计算结果和大响应内容。

| 指标         | 测试负载                                   |
| ------------ | ------------------------------------------ |
| 平均往返延迟 | 1,000 次 `calculator` 请求                 |
| 串行吞吐     | 10,000 次 `calculator` 请求                |
| 大响应耗时   | 10 次 `echo-big` 请求，每次返回 1 MiB 文本 |

Electron 根目录的 `npm run bench` 比较的是 TypeScript 服务与 C++ 服务，两边均使用 stdio。

## 5. 功能与实现细节

```mermaid
flowchart LR
    A["Python · StdioTransport"] --> B["mcp-server · stdin/stdout"]
    C["C++ 基准客户端"] --> B
    C --> D["mcp-server-ipc · 命名管道 + 共享内存"]
    B --> E["mcp-core · Server::handle"]
    D --> E
    E --> F["tools/list · 返回工具定义"]
    E --> G["tools/call · 查找并执行工具"]
    G --> H["builtin_tools.cpp · 工具实现"]
```

1. **注册工具**。服务的 `main()` 创建 `mcp::Server`，再调用 `registerBuiltinTools()`，把工具名、描述、参数结构和 C++ 处理函数注册在一起。
2. **接收请求**。stdio 使用 `std::getline()` 从 stdin 读取一行 JSON。Windows IPC 服务收到管道信号后，从共享内存读取指定字节数的 JSON。
3. **调用工具**。`Server::handle()` 解析请求并按 `method` 分发。`tools/list` 返回工具描述和 `inputSchema`。`tools/call` 根据 `params.name` 查找处理函数，将 `params.arguments` 传入函数。
4. **返回结果**。协议层保留请求 ID，将工具文本写入 `result.content[0].text`。除零等工具失败使用 `result.isError`，未知工具等分发失败进入 JSON-RPC 的 `error`。stdio 响应写入 stdout 并立即刷新，日志写入 stderr。

### 内置工具

| 工具               | 参数              | 实现                                                            |
| ------------------ | ----------------- | --------------------------------------------------------------- |
| `calculator`       | `a`、`b`、`op`    | 支持 `add`、`sub`、`mul`、`div`，返回算式和结果                 |
| `get-current-time` | 无                | 读取服务进程所在机器的本地时间                                  |
| `prime-count`      | `n`               | 用埃拉托色尼筛统计 2 到 `n` 的素数，返回数量和耗时。上限为 1 亿 |
| `echo-big`         | `size`            | 返回指定字节数的重复字符，用于测量大响应                        |
| `read-file`        | `path`            | 读取文件并通过 JSON 返回内容，适合 UTF-8 文本                   |
| `write-file`       | `path`、`content` | 创建或覆盖文件，返回写入的字节数                                |
| `list-dir`         | `path`            | 枚举指定目录的一级文件和子目录                                  |

新增工具时，在 [builtin_tools.cpp](src/tools/builtin_tools.cpp) 实现处理函数，再在 `registerBuiltinTools()` 登记其名称、参数和函数。两个服务启动时都会加载该工具，客户端可通过 `tools/list` 发现它。

## 6. 两种传输方式对比

| 维度       | stdio                                        | Windows 命名管道 + 共享内存                                        |
| ---------- | -------------------------------------------- | ------------------------------------------------------------------ |
| 连接       | 父进程启动子进程时接管 stdin 和 stdout       | 客户端按约定的名称连接管道、打开内存映射                           |
| 消息边界   | 一行 JSON 对应一条消息，以 LF 分隔（NDJSON） | 管道传送 `CtrlMsg{cmd, size}`，`size` 表示共享内存中的 JSON 字节数 |
| 一次往返   | 客户端写 stdin，服务端从 stdout 返回一行响应 | 双方各自写入共享内存，再通过管道通知对方读取                       |
| 平台与接入 | 可跨平台，已接入 Electron                    | Windows 专用，由 C++ 基准客户端接入                                |
| 资源与负载 | 使用进程标准流，接入步骤少                   | 需要管理管道和 64 MiB 内存映射，完整 JSON 消息必须放得下           |

Windows IPC 当前由客户端串行完成一问一答，请求和响应复用同一个 64 MiB 缓冲区。容量计算包含 JSON 外层字段，所以 `echo-big` 在这条传输上的可用文本长度略低于 64 MiB。应用仍会在字符串和共享内存之间复制数据，性能以本机运行的基准结果为准。
