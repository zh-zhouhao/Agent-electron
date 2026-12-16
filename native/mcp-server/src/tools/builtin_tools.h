#pragma once

namespace mcp {

class Server;

// 将内置工具按固定顺序注册到服务端，供两种传输复用。
void registerBuiltinTools(Server& server);

} // namespace mcp
