#include "protocol/mcp_server.h"

#include <iostream>
#include <stdexcept>
#include <utility>

namespace mcp {

void Server::registerTool(Tool tool) {
    std::cerr << "[MiniMCP-C++] 注册工具: " << tool.name << std::endl;
    tools_.push_back(std::move(tool));
}

std::string Server::handle(const std::string& request) const {
    int id = 0;
    try {
        // 1. 解析请求，保留原 ID 供客户端匹配响应。
        const json message = json::parse(request);
        id = message.value("id", 0);
        const std::string method = message.value("method", "");
        std::cerr << "[MiniMCP-C++] 收到请求 method = " << method << std::endl;

        // 2. 按 JSON-RPC 方法分发。
        json result;
        if (method == "tools/list") {
            result = listTools();
        } else if (method == "tools/call") {
            result = callTool(message.at("params"));
        } else {
            throw std::runtime_error("未知方法: " + method);
        }

        // 3. 统一封装成功响应或协议错误。
        const json response = {{"jsonrpc", "2.0"}, {"id", id}, {"result", result}};
        return response.dump();
    } catch (const std::exception& error) {
        const json response = {
            {"jsonrpc", "2.0"},
            {"id", id},
            {"error", {{"code", -32603}, {"message", error.what()}}}
        };
        return response.dump();
    }
}

json Server::listTools() const {
    json tools = json::array();
    for (const auto& tool : tools_) {
        tools.push_back({
            {"name", tool.name},
            {"description", tool.description},
            {"inputSchema", tool.inputSchema}
        });
    }
    return {{"tools", tools}};
}

json Server::callTool(const json& params) const {
    // 1. 读取工具名和参数，查找注册表中的实现。
    const std::string name = params.value("name", "");
    const json args = params.value("arguments", json::object());
    for (const auto& tool : tools_) {
        if (tool.name != name) continue;

        // 2. 执行 handler，并将结果封装为 MCP 的文本内容。
        // 调用参数可能包含文件正文等业务数据，诊断日志只保留工具名。
        std::cerr << "[MiniMCP-C++] 执行工具: " << name << std::endl;
        const ToolResult result = tool.handler(args);
        return {
            {"content", json::array({{{"type", "text"}, {"text", result.text}}})},
            {"isError", result.isError}
        };
    }

    throw std::runtime_error("未知工具: " + name);
}

} // namespace mcp
