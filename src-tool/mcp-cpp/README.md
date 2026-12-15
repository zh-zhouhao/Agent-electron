# C++ 版 MCP Server（工具下沉原生）

用 C++ 手搓一个真正的 MCP Server，跑在独立进程里，通过 **stdio**（stdin/stdout）暴露工具，能被 Electron 侧的 TS `StdioTransport` 直接 spawn 调用。

## 为什么要做这个？

这是「C++/Qt 高性能底座」的**第一步落地**：证明 MCP 协议是**语言无关**的——Server 用 JS 写还是 C++ 写，Client 完全无感知。

```
electron-app（TS 侧）                    mcp-cpp（C++ 侧）
┌─────────────────────────┐      stdio       ┌──────────────────────────┐
│ MiniMcpClient            │ ── NDJSON ──→   │ mcp-server.exe            │
│   └─ StdioTransport      │ ←─ JSON-RPC ──  │   ├─ calculator（四则运算）│
│       spawn(exe)         │                 │   ├─ get-current-time     │
└─────────────────────────┘                 │   └─ prime-count（筛法）  │
                                             └──────────────────────────┘
```

## 目录结构

```
mcp-cpp/
├── CMakeLists.txt
├── src/
│   └── mcp_server.cpp   # C++ MCP Server 主程序
├── include/
│   └── nlohmann/json.hpp # header-only JSON 库（v3.11.3）
└── test.js              # 独立验证脚本（spawn exe 发 JSON-RPC）
```

## 构建

```powershell
cmake --preset windows-vs2022
cmake --build --preset windows-release
# 产物：build/exe/mcp-server/mcp-server.exe
```

> Preset 使用 Visual Studio 2022 x64 生成器，不依赖额外安装的 Ninja，也不受 PATH 中 MinGW/depot_tools 的影响。
> 如果 `build` 曾由其他目录复制而来，或更换过生成器，首次改用 `cmake --preset windows-vs2022 --fresh`。

## 测试

**方式 1：独立 Node 脚本**

```powershell
node test.js
```

**方式 2：复用 TS 侧 StdioTransport（最有说服力）**

在 `electron-app` 目录下：

```powershell
npm run mcp:cpp
```

它会用 TS 的 `MiniMcpClient` + `StdioTransport`（协议代码**一字不改**），只把 spawn 目标从 `stdio-server.js` 换成 C++ exe。

## 七个工具

| 工具               | 说明                   | 特点                                                   |
| ------------------ | ---------------------- | ------------------------------------------------------ |
| `calculator`       | 四则运算               | 对齐 TS 版，证明同一协议下工具下沉                     |
| `get-current-time` | 系统时间               | 无参工具，最小形态                                     |
| `prime-count`      | 埃氏筛统计 [2,n] 素数  | **C++ 高性能卖点**：CPU+内存密集，1000 万内素数约 24ms |
| `echo-big`         | 返回指定字节数字符串   | 测试大 payload 传输性能                                |
| `read-file`        | 读取本地文件内容       | **文件系统生态**：agent 能读桌面文件                   |
| `write-file`       | 写入本地文件（覆盖写） | **文件系统生态**：生成代码/报告落盘                    |
| `list-dir`         | 列出目录下文件/子目录  | **文件系统生态**：让 agent 看到文件结构                |

## 关键技术点

1. **协议 = JSON-RPC 2.0**：`tools/list`、`tools/call` 两个方法，和 TS 版 `mini.ts` 一字对应。
2. **传输 = NDJSON**：stdin 逐行读请求，stdout 逐行写响应，`std::cout.flush()` 必须显式（管道全缓冲）。
3. **stdio 铁律**：stdout 只能写协议 JSON，日志走 `std::cerr`。
4. **UTF-8 输出**：MSVC 编译加 `/utf-8`，stdout 设 `_O_BINARY` 避免 `\n` 变 `\r\n`。
5. **nlohmann 陷阱**：`json j = {{"k", int64}, {"k", double}}` 混用 initializer_list 会导致 key 误解析，改用 `operator[]` 赋值。

## 传输层：stdio vs IPC（命名管道 + 共享内存）

协议层（`mcp_core.h` 的 `handle()`）与传输无关，可以插上不同的「管道」：

| 文件                     | 传输层              | 说明                                 |
| ------------------------ | ------------------- | ------------------------------------ |
| `src/mcp_server.cpp`     | stdio               | stdin/stdout 逐行 NDJSON             |
| `src/mcp_server_ipc.cpp` | 命名管道 + 共享内存 | 管道传信令，共享内存传数据（零拷贝） |
| `src/mcp_client_ipc.cpp` | 两种都测            | 自动 spawn 两个 server，做性能对比   |

**IPC 传输设计**（呼应 `d:\study\ipc`）：

- 命名管道（`PIPE_TYPE_MESSAGE`）= 信令通道，传 `CtrlMsg{cmd,size}`；
- 共享内存（64MB）= 数据通道，承载 JSON-RPC payload；
- 阻塞 ReadFile/WriteFile 天然串行化，无需额外锁。

**性能对比结果**（同一份协议层/工具，唯一变量是传输层）：

| 维度                   | stdio               | IPC                 | 加速      |
| ---------------------- | ------------------- | ------------------- | --------- |
| 往返延迟（calculator） | 0.026 ms            | 0.022 ms            | 1.18x     |
| 吞吐（串行）           | 38856 req/s         | 40478 req/s         | 1.04x     |
| 大 payload 1MB         | 6.30 ms（159 MB/s） | 4.19 ms（239 MB/s） | **1.50x** |

> 结论：小消息两者接近（延迟本身微秒级），**大 payload 共享内存零拷贝优势明显**（1.5x）。这正是「高性能底座」的传输层升级路径。

## 构建与运行

```powershell
cmake --preset windows-vs2022
cmake --build --preset windows-release

# 跑传输层对比 benchmark（会自动 spawn 两个 server）
cd build\exe\mcp-client-ipc
.\mcp-client-ipc.exe
```

## 下一步（可选）

- 接入 `llama.cpp` 跑本地 embedding，展示真正的原生高性能
- 把 `calculator` 下沉后，让 agent 主循环的 `executeTool` 也走这个 C++ exe
- 共享内存升级为环形缓冲区 + 事件同步，支持并发请求
