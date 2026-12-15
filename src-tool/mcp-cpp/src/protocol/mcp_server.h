#pragma once

#include <nlohmann/json.hpp>

#include <functional>
#include <string>
#include <vector>

namespace mcp {

using json = nlohmann::json;

struct ToolResult {
    std::string text;
    bool isError = false;
};

// 描述用于发现工具，handler 用于执行工具。
struct Tool {
    std::string name;
    std::string description;
    json inputSchema;
    std::function<ToolResult(const json&)> handler;
};

class Server {
public:
    void registerTool(Tool tool);
    std::string handle(const std::string& request) const;

private:
    json listTools() const;
    json callTool(const json& params) const;

    std::vector<Tool> tools_;
};

} // namespace mcp
