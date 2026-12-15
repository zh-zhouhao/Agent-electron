#include "benchmark/transport_benchmark.h"
#include "transport/windows_clients.h"

#include <nlohmann/json.hpp>

#include <chrono>
#include <cstdio>
#include <stdexcept>
#include <string>

namespace mcp {
namespace {

using json = nlohmann::json;

std::string makeRequest(int id, const std::string& method, const json& params) {
    return json{{"jsonrpc", "2.0"}, {"id", id}, {"method", method}, {"params", params}}.dump();
}

std::string calculatorRequest(int id) {
    return makeRequest(id, "tools/call",
        {{"name", "calculator"}, {"arguments", {{"a", 6}, {"b", 7}, {"op", "mul"}}}});
}

std::string toolText(const std::string& response) {
    const json message = json::parse(response);
    const auto& result = message.at("result");
    if (result.at("isError").get<bool>()) {
        throw std::runtime_error("基准请求执行工具失败");
    }
    return result.at("content").at(0).at("text").get<std::string>();
}

template <typename Client>
double measureRequests(const Client& client, const std::string& request, int count) {
    const auto start = std::chrono::steady_clock::now();
    for (int i = 0; i < count; ++i) client.request(request);
    const auto elapsed = std::chrono::steady_clock::now() - start;
    return std::chrono::duration<double, std::milli>(elapsed).count();
}

// 先验证两种传输返回同一份工具定义，再开始计时。
void validateToolLists(const StdioClient& stdio, const IpcClient& ipc) {
    const std::string request = makeRequest(1, "tools/list", json::object());
    const json stdioTools = json::parse(stdio.request(request)).at("result").at("tools");
    const json ipcTools = json::parse(ipc.request(request)).at("result").at("tools");
    if (!stdioTools.is_array() || stdioTools.empty() || stdioTools != ipcTools) {
        throw std::runtime_error("两种传输返回的工具清单不一致");
    }

    std::printf("[验证] stdio tools/list 返回 %zu 个工具\n", stdioTools.size());
    std::printf("[验证] IPC   tools/list 返回 %zu 个工具\n\n", ipcTools.size());
}

void compareLatency(const StdioClient& stdio, const IpcClient& ipc) {
    constexpr int count = 1000;
    const std::string request = calculatorRequest(2);

    // 先检查两条链路的计算结果，再统计平均往返延迟。
    if (toolText(stdio.request(request)) != "6 mul 7 = 42"
        || toolText(ipc.request(request)) != "6 mul 7 = 42") {
        throw std::runtime_error("计算器响应校验失败");
    }
    const double stdioMs = measureRequests(stdio, request, count) / count;
    const double ipcMs = measureRequests(ipc, request, count) / count;

    std::printf("[延迟] calculator 单次往返平均（%d 次）\n", count);
    std::printf("        stdio : %.3f ms\n", stdioMs);
    std::printf("        IPC   : %.3f ms\n", ipcMs);
    std::printf("        加速  : %.2fx\n\n", stdioMs / ipcMs);
}

void compareThroughput(const StdioClient& stdio, const IpcClient& ipc) {
    constexpr int count = 10000;
    const std::string request = calculatorRequest(3);

    // 使用同一份请求串行执行，按总耗时换算成每秒完成的请求数。
    const double stdioMs = measureRequests(stdio, request, count);
    const double ipcMs = measureRequests(ipc, request, count);
    const double stdioRps = count / (stdioMs / 1000.0);
    const double ipcRps = count / (ipcMs / 1000.0);

    std::printf("[吞吐] calculator 串行 %d 次\n", count);
    std::printf("        stdio : %7.1f req/s（%.1f ms）\n", stdioRps, stdioMs);
    std::printf("        IPC   : %7.1f req/s（%.1f ms）\n", ipcRps, ipcMs);
    std::printf("        加速  : %.2fx\n\n", ipcRps / stdioRps);
}

void compareLargeResponses(const StdioClient& stdio, const IpcClient& ipc) {
    constexpr int bytes = 1024 * 1024;
    constexpr int count = 10;
    const std::string request = makeRequest(4, "tools/call",
        {{"name", "echo-big"}, {"arguments", {{"size", bytes}}}});

    // 确认两条链路完整返回同一份文本，再记录端到端耗时。
    const std::string expected(bytes, 'x');
    if (toolText(stdio.request(request)) != expected || toolText(ipc.request(request)) != expected) {
        throw std::runtime_error("大响应内容校验失败");
    }
    const double stdioMs = measureRequests(stdio, request, count) / count;
    const double ipcMs = measureRequests(ipc, request, count) / count;

    std::printf("[大响应] echo-big 返回 1 MiB 单次平均（%d 次）\n", count);
    std::printf("        stdio : %.3f ms（%.1f MiB/s）\n", stdioMs, 1000.0 / stdioMs);
    std::printf("        IPC   : %.3f ms（%.1f MiB/s）\n", ipcMs, 1000.0 / ipcMs);
    std::printf("        加速  : %.2fx\n\n", stdioMs / ipcMs);
}

} // namespace

int runTransportBenchmark() {
    SetConsoleOutputCP(CP_UTF8);
    std::printf("=== MCP 传输层性能对比：stdio vs IPC（命名管道 + 共享内存） ===\n\n");

    // 1. 从基准程序的运行目录启动同一 build/exe 下的两个服务。
    StdioClient stdio;
    if (!stdio.start(L"..\\mcp-server\\mcp-server.exe")) {
        std::fprintf(stderr, "[bench] 启动 stdio 服务失败\n");
        return 1;
    }

    IpcClient ipc;
    if (!ipc.start(L"..\\mcp-server-ipc\\mcp-server-ipc.exe")) {
        std::fprintf(stderr, "[bench] 启动或连接 Windows IPC 服务失败\n");
        return 1;
    }

    // 2. 验证工具目录，再对相同负载做三组比较。
    try {
        validateToolLists(stdio, ipc);
        compareLatency(stdio, ipc);
        compareThroughput(stdio, ipc);
        compareLargeResponses(stdio, ipc);
    } catch (const std::exception& error) {
        std::fprintf(stderr, "[bench] %s\n", error.what());
        return 1;
    }

    // 3. 客户端析构时关闭连接并回收子进程。
    std::printf("[bench] 完成\n");
    return 0;
}

} // namespace mcp
