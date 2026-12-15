#include "transport/server_transport.h"
#include "protocol/mcp_server.h"

#include <iostream>
#include <string>

#ifdef _WIN32
#include <cstdio>
#include <fcntl.h>
#include <io.h>
#endif

namespace mcp {

int runStdioServer(const Server& server) {
    // 1. 准备标准输出。Windows 使用 LF 作为消息分隔符。
#ifdef _WIN32
    _setmode(_fileno(stdout), _O_BINARY);
#endif

    std::cerr << "[MiniMCP-C++] C++ MCP Server(stdio) 子进程已启动，等待 stdin 请求..." << std::endl;

    // 2. 每行是一条请求。日志使用 stderr，stdout 专用于协议响应。
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        const std::string response = server.handle(line);
        std::cout << response << '\n';
        std::cout.flush();
    }

    return 0;
}

} // namespace mcp
