// mcp_core.h —— MCP 协议核心（与传输层无关）
//
// 把「工具定义 + JSON-RPC 分发」抽成 header-only 的协议层，
// 让 stdio 版（mcp_server.cpp）和 IPC 版（mcp_server_ipc.cpp）都能复用，
// 证明 MCP 的「传输层可替换」：协议（JSON-RPC 2.0）一分不变，
// 换的只是「怎么把 JSON 字符串从 A 送到 B」。
//
// 分层视图：
//   ┌──────────────────────────────────────────┐
//   │ 协议层（本文件）                          │
//   │   Tool / registerTool / handle(json)      │
//   │   输入输出都是「JSON 字符串」，不管传输     │
//   ├──────────────────────────────────────────┤
//   │ 传输层                                    │
//   │   stdio（mcp_server.cpp）                 │
//   │   IPC：命名管道+共享内存（mcp_server_ipc） │
//   └──────────────────────────────────────────┘
//
// 注意：header 里定义的全局变量和函数都要加 inline，
//       避免被多个 .cpp include 时产生多重定义。

#pragma once

#include <nlohmann/json.hpp>

#include <chrono>
#include <cmath>
#include <cstdint>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

using json = nlohmann::json;

// ==================== 工具类型定义 ====================
// 一个工具 = 一份「说明书」 + 一份「实现」。
//   - name/description/inputSchema：说明书，会被原样发给 LLM；
//   - handler：实现，真正干活（LLM 看不到也执行不了）。
struct ToolResult {
    std::string text;
    bool isError = false;
};

struct Tool {
    std::string name;
    std::string description;
    json inputSchema; // JSON Schema：写给 LLM 看的「参数长什么样」
    std::function<ToolResult(const json& args)> handler;
};

// ==================== 工具注册表 ====================
inline std::vector<Tool> g_tools;

inline void registerTool(Tool t) {
    std::cerr << "[MiniMCP-C++] 注册工具: " << t.name << std::endl;
    g_tools.push_back(std::move(t));
}

// ==================== 工具 1：calculator（对齐 TS 版） ====================
inline ToolResult calculator(const json& args) {
    const double a = args.value("a", 0.0);
    const double b = args.value("b", 0.0);
    const std::string op = args.value("op", "");

    double result = 0.0;
    if (op == "add") {
        result = a + b;
    } else if (op == "sub") {
        result = a - b;
    } else if (op == "mul") {
        result = a * b;
    } else if (op == "div") {
        if (b == 0.0) return {"错误：除数不能为 0", true};
        result = a / b;
    } else {
        return {"错误：未知运算符 " + op, true};
    }

    std::ostringstream oss;
    oss << a << " " << op << " " << b << " = " << result;
    return {oss.str(), false};
}

// ==================== 工具 2：get-current-time（对齐 TS 版） ====================
inline ToolResult getCurrentTime(const json&) {
    const auto now = std::chrono::system_clock::now();
    const std::time_t t = std::chrono::system_clock::to_time_t(now);

    std::tm tmBuf{};
#ifdef _WIN32
    localtime_s(&tmBuf, &t);
#else
    localtime_r(&t, &tmBuf);
#endif

    char buf[64];
    std::strftime(buf, sizeof(buf), "%Y-%m-%d %H:%M:%S", &tmBuf);
    return {std::string(buf), false};
}

// ==================== 工具 3：prime-count（C++ 高性能特色） ====================
// 埃拉托色尼筛统计 [2, n] 内素数个数。
// CPU + 内存双密集的典型场景——正是 C++ 相对 JS/Node 的优势：
//   无 GC 停顿、内存布局紧凑（vector<bool> 按 bit 存）、原生循环速度。
inline ToolResult primeCount(const json& args) {
    const int64_t n = args.value("n", 0LL);
    if (n < 2) return {"错误：n 必须 >= 2", true};
    if (n > 100000000) return {"错误：n 不能超过 1 亿（避免内存占用过大）", true};

    const auto start = std::chrono::steady_clock::now();

    std::vector<bool> isPrime(static_cast<size_t>(n) + 1, true);
    isPrime[0] = isPrime[1] = false;

    int64_t count = 0;
    for (int64_t i = 2; i <= n; ++i) {
        if (isPrime[static_cast<size_t>(i)]) {
            ++count;
            for (int64_t j = i * i; j <= n; j += i) {
                isPrime[static_cast<size_t>(j)] = false;
            }
        }
    }

    const auto end = std::chrono::steady_clock::now();
    const double ms = std::chrono::duration<double, std::milli>(end - start).count();

    // 注意：不用 initializer_list 构造，避免 nlohmann 的 {key, value} 类型推断歧义
    // （{key, int64_t} 与 {key, double} 混用时 key 可能被误解析）。
    json result;
    result["range"] = "2 ~ " + std::to_string(n);
    result["素数个数"] = count;
    result["耗时毫秒"] = ms;
    return {result.dump(2), false};
}

// ==================== 工具 4：echo-big（测试大 payload 传输） ====================
// 返回指定字节数的字符串。用途：对比 stdio 与共享内存在大 payload 下的传输性能。
// 计算几乎为零（纯内存填充），瓶颈完全在「传输层」，因此能干净地测出传输开销。
inline ToolResult echoBig(const json& args) {
    const int64_t size = args.value("size", 1024LL);
    const int64_t kMax = 64LL * 1024 * 1024; // 64MB 上限，匹配共享内存容量
    if (size < 0 || size > kMax) return {"错误：size 必须在 0 ~ 64MB", true};

    std::string s(static_cast<size_t>(size), 'x');
    return {std::move(s), false};
}

// ==================== 工具 5：read-file（文件系统生态） ====================
// 读取本地文件内容返回给 LLM。对应 MCP 官方 reference servers 的 filesystem。
// 让 agent 从「纯计算」升级为「能读写桌面本地文件」的实用助手。
inline ToolResult readFile(const json& args) {
    const std::string path = args.value("path", "");
    if (path.empty()) return {"错误：path 不能为空", true};

    std::ifstream in(path, std::ios::binary);
    if (!in) return {"错误：无法打开文件 " + path, true};

    std::ostringstream oss;
    oss << in.rdbuf();
    return {oss.str(), false};
}

// ==================== 工具 6：write-file（文件系统生态） ====================
// 把 LLM 生成的文本写入本地文件（覆盖写）。可用于生成代码/报告/笔记并落盘。
inline ToolResult writeFile(const json& args) {
    const std::string path = args.value("path", "");
    const std::string content = args.value("content", "");
    if (path.empty()) return {"错误：path 不能为空", true};

    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    if (!out) return {"错误：无法写入文件 " + path, true};
    out << content;
    out.close();

    return {"已写入 " + std::to_string(content.size()) + " 字节到 " + path, false};
}

// ==================== 工具 7：list-dir（文件系统生态） ====================
// 列出目录下的文件和子目录，让 LLM 能「看到」本地文件结构。
inline ToolResult listDir(const json& args) {
    const std::string path = args.value("path", "");
    if (path.empty()) return {"错误：path 不能为空", true};

    std::error_code ec;
    if (!std::filesystem::is_directory(path, ec)) {
        return {"错误：目录不存在或不是目录 " + path, true};
    }

    json entries = json::array();
    for (const auto& e : std::filesystem::directory_iterator(path, ec)) {
        if (ec) break;
        json item;
        item["name"] = e.path().filename().string();
        item["type"] = e.is_directory() ? "dir" : "file";
        entries.push_back(item);
    }
    if (ec) return {"错误：读取目录失败：" + ec.message(), true};

    json result;
    result["path"] = path;
    result["entries"] = entries;
    return {result.dump(2), false};
}

// ==================== 注册全部工具 ====================
inline void registerAllTools() {
    registerTool({
        "calculator",
        "对两个数字做加减乘除四则运算",
        {
            {"type", "object"},
            {"properties", {
                {"a", {{"type", "number"}, {"description", "左操作数"}}},
                {"b", {{"type", "number"}, {"description", "右操作数"}}},
                {"op", {{"type", "string"}, {"enum", {"add", "sub", "mul", "div"}}, {"description", "运算符"}}}
            }},
            {"required", {"a", "b", "op"}}
        },
        calculator
    });

    registerTool({
        "get-current-time",
        "获取当前的系统时间",
        {{"type", "object"}, {"properties", json::object()}},
        getCurrentTime
    });

    registerTool({
        "prime-count",
        "统计 [2, n] 内素数个数（CPU 密集，展示 C++ 高性能）",
        {
            {"type", "object"},
            {"properties", {
                {"n", {{"type", "integer"}, {"description", "统计上限（>=2，最大 1 亿）"}}}
            }},
            {"required", {"n"}}
        },
        primeCount
    });

    registerTool({
        "echo-big",
        "返回指定字节数的字符串（测试大 payload 传输性能）",
        {
            {"type", "object"},
            {"properties", {
                {"size", {{"type", "integer"}, {"description", "返回的字节数（0 ~ 64MB）"}}}
            }},
            {"required", {"size"}}
        },
        echoBig
    });

    // ---- 文件系统生态工具（对应 MCP 官方 reference servers 的 filesystem）----
    registerTool({
        "read-file",
        "读取本地文件的内容并返回（文本或二进制）",
        {
            {"type", "object"},
            {"properties", {
                {"path", {{"type", "string"}, {"description", "要读取的文件绝对路径"}}}
            }},
            {"required", {"path"}}
        },
        readFile
    });

    registerTool({
        "write-file",
        "把指定文本内容写入本地文件（覆盖写，文件不存在则创建）",
        {
            {"type", "object"},
            {"properties", {
                {"path", {{"type", "string"}, {"description", "要写入的文件绝对路径"}}},
                {"content", {{"type", "string"}, {"description", "要写入的文件内容"}}}
            }},
            {"required", {"path", "content"}}
        },
        writeFile
    });

    registerTool({
        "list-dir",
        "列出目录下的文件和子目录（只列一级，不递归）",
        {
            {"type", "object"},
            {"properties", {
                {"path", {{"type", "string"}, {"description", "要列出的目录绝对路径"}}}
            }},
            {"required", {"path"}}
        },
        listDir
    });
}

// ==================== JSON-RPC 分发（协议枢纽） ====================
// 对应 TS 版 MiniMcpServer.handle()：根据 method 分发到 tools/list、tools/call。
// 输入输出都是「JSON 字符串」—— 与传输层（stdio / IPC）完全无关。
inline std::string handle(const std::string& jsonStr) {
    int id = 0;
    try {
        const json req = json::parse(jsonStr);
        id = req.value("id", 0);
        const std::string method = req.value("method", "");

        std::cerr << "[MiniMCP-C++] 收到请求 method = " << method << std::endl;

        json result;

        // MCP 方法 1：tools/list —— 「你有哪些工具？」
        if (method == "tools/list") {
            json tools = json::array();
            for (const auto& t : g_tools) {
                tools.push_back({
                    {"name", t.name},
                    {"description", t.description},
                    {"inputSchema", t.inputSchema}
                });
            }
            result = {{"tools", tools}};
        }
        // MCP 方法 2：tools/call —— 「帮我执行某个工具」
        else if (method == "tools/call") {
            const std::string name = req["params"].value("name", "");
            const json args = req["params"].value("arguments", json::object());

            const Tool* found = nullptr;
            for (const auto& t : g_tools) {
                if (t.name == name) { found = &t; break; }
            }
            if (!found) {
                throw std::runtime_error("未知工具: " + name);
            }

            std::cerr << "[MiniMCP-C++] 执行工具: " << name << " 参数 = " << args.dump() << std::endl;
            const ToolResult out = found->handler(args);

            result = {
                {"content", json::array({{{"type", "text"}, {"text", out.text}}})},
                {"isError", out.isError}
            };
        } else {
            throw std::runtime_error("未知方法: " + method);
        }

        const json resp = {
            {"jsonrpc", "2.0"},
            {"id", id},
            {"result", result}
        };
        return resp.dump();
    } catch (const std::exception& e) {
        // 出错时返回 JSON-RPC 错误对象（对应 TS 版 catch 分支）
        const json resp = {
            {"jsonrpc", "2.0"},
            {"id", id},
            {"error", {{"code", -32603}, {"message", e.what()}}}
        };
        return resp.dump();
    }
}
