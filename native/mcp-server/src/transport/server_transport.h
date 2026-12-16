#pragma once

namespace mcp {

class Server;

// 两种服务端传输使用同一套请求分发。
int runStdioServer(const Server& server);
int runWindowsIpcServer(const Server& server);

} // namespace mcp
