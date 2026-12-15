// mcp_server.cpp —— C++ 手搓 MCP Server（stdio 传输版）
//
// 这是「高性能底座」的传输层实现之一：stdio（stdin/stdout）。
// 协议层（工具定义 + JSON-RPC 分发）已抽到 mcp_core.h，本文件只负责传输。
//
// 对应关系：
//   mcp_core.h 的 handle()      <->  TS 版 MiniMcpServer.handle()
//   本文件的 stdio 主循环         <->  TS 版 stdio-server.ts
//   传输格式：NDJSON（一行一个 JSON）
//
// 铁律（stdio 传输）：stdout 只能写协议 JSON，日志必须走 stderr（std::cerr）。

#include "mcp_core.h"

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

// ==================== 主循环：stdio 传输 ====================
// 对应 TS 版 stdio-server.ts：stdin 逐行读请求 → handle → stdout 逐行写响应。
int main() {
#ifdef _WIN32
    // stdout 设为二进制模式：保证一行一个 JSON、以 '\n' 结尾（NDJSON 铁律），
    // 避免 Windows 文本模式把 '\n' 悄悄转成 '\r\n'。
    _setmode(_fileno(stdout), _O_BINARY);
#endif

    // 注册工具（工具逻辑在 mcp_core.h，协议仍是 JSON-RPC 2.0）
    registerAllTools();

    std::cerr << "[MiniMCP-C++] C++ MCP Server(stdio) 子进程已启动，等待 stdin 请求..." << std::endl;

    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        const std::string resp = handle(line);
        std::cout << resp << "\n";
        std::cout.flush(); // 关键：管道连接时 stdout 全缓冲，必须显式 flush
    }

    return 0;
}
