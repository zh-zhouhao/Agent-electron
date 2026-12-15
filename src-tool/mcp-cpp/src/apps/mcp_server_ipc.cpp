#include "protocol/mcp_server.h"
#include "tools/builtin_tools.h"
#include "transport/server_transport.h"

int main() {
    mcp::Server server;
    mcp::registerBuiltinTools(server);
    return mcp::runWindowsIpcServer(server);
}
