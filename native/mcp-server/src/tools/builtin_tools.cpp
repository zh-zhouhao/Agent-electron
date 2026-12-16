#include "tools/builtin_tools.h"

#include "protocol/mcp_server.h"

#include <chrono>
#include <cstdint>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <utility>
#include <vector>

namespace mcp {
namespace {

ToolResult calculator(const json& args) {
    // 1. 读取两个操作数与运算类型。
    const double a = args.value("a", 0.0);
    const double b = args.value("b", 0.0);
    const std::string op = args.value("op", "");

    // 2. 执行运算，并向客户端报告无效运算和除零。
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

    // 3. 把算式和结果转换为工具响应文本。
    std::ostringstream oss;
    oss << a << " " << op << " " << b << " = " << result;
    return {oss.str(), false};
}

// 将系统时间转换成服务进程所在时区的日期和时间。
ToolResult getCurrentTime(const json&) {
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

// 使用埃拉托色尼筛统计 [2, n] 内的素数，并记录筛选用时。
ToolResult primeCount(const json& args) {
    // 1. 检查统计范围，限制筛表的内存占用。
    const int64_t n = args.value("n", 0LL);
    if (n < 2) return {"错误：n 必须 >= 2", true};
    if (n > 100000000) return {"错误：n 不能超过 1 亿（避免内存占用过大）", true};

    const auto start = std::chrono::steady_clock::now();

    // 2. 发现一个素数时，从它的平方开始标记其倍数为合数。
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

    // 3. 组装响应文本，数量使用整数，耗时使用浮点数。
    json result;
    result["range"] = "2 ~ " + std::to_string(n);
    result["素数个数"] = count;
    result["耗时毫秒"] = ms;
    return {result.dump(2), false};
}

// 构造指定长度的文本，供基准测试测量大响应。
ToolResult echoBig(const json& args) {
    const int64_t size = args.value("size", 1024LL);
    const int64_t kMax = 64LL * 1024 * 1024; // 工具文本上限，Windows IPC 另检查完整消息。
    if (size < 0 || size > kMax) return {"错误：size 必须在 0 ~ 64MB", true};

    std::string s(static_cast<size_t>(size), 'x');
    return {std::move(s), false};
}

// 用二进制模式读取文件字节，响应交给协议层编码。
ToolResult readFile(const json& args) {
    const std::string path = args.value("path", "");
    if (path.empty()) return {"错误：path 不能为空", true};

    // JSON-RPC 传输 UTF-8。在 Windows 上转换成原生路径，保留中文目录和文件名。
    std::ifstream in(std::filesystem::u8path(path), std::ios::binary);
    if (!in) return {"错误：无法打开文件 " + path, true};

    std::ostringstream oss;
    oss << in.rdbuf();
    return {oss.str(), false};
}

// 以覆盖方式写入指定内容。
ToolResult writeFile(const json& args) {
    const std::string path = args.value("path", "");
    const std::string content = args.value("content", "");
    if (path.empty()) return {"错误：path 不能为空", true};

    std::ofstream out(std::filesystem::u8path(path), std::ios::binary | std::ios::trunc);
    if (!out) return {"错误：无法写入文件 " + path, true};
    out << content;
    out.close();

    return {"已写入 " + std::to_string(content.size()) + " 字节到 " + path, false};
}

// 枚举指定目录的一级条目。
ToolResult listDir(const json& args) {
    const std::string path = args.value("path", "");
    if (path.empty()) return {"错误：path 不能为空", true};

    std::error_code ec;
    const auto directory = std::filesystem::u8path(path);
    if (!std::filesystem::is_directory(directory, ec)) {
        return {"错误：目录不存在或不是目录 " + path, true};
    }

    json entries = json::array();
    for (const auto& e : std::filesystem::directory_iterator(directory, ec)) {
        if (ec) break;
        json item;
        item["name"] = e.path().filename().u8string();
        item["type"] = e.is_directory() ? "dir" : "file";
        entries.push_back(item);
    }
    if (ec) return {"错误：读取目录失败：" + ec.message(), true};

    json result;
    result["path"] = path;
    result["entries"] = entries;
    return {result.dump(2), false};
}

} // namespace

void registerBuiltinTools(Server& server) {
    server.registerTool({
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

    server.registerTool({
        "get-current-time",
        "获取当前的系统时间",
        {{"type", "object"}, {"properties", json::object()}},
        getCurrentTime
    });

    server.registerTool({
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

    server.registerTool({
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

    // 文件系统工具和计算工具使用相同的注册结构。
    server.registerTool({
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

    server.registerTool({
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

    server.registerTool({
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

} // namespace mcp
