// mcp_client_ipc.cpp —— IPC 客户端 + 传输层性能对比 benchmark
//
// 目的：量化「命名管道 + 共享内存」相对 stdio 的传输性能优势。
//
// 对比方法（公平性）：
//   - 两个 server 用的是同一份协议层（mcp_core.h 的 handle），工具一字不差；
//   - 唯一变量是「传输层」：stdio（stdin/stdout 管道） vs IPC（命名管道+共享内存）；
//   - 同一个 client 进程内，用同一套请求/计时代码分别测两种传输。
//
// 三个维度：
//   1. 往返延迟：calculator（计算≈0），瓶颈纯在传输，测单次平均延迟；
//   2. 吞吐    ：calculator 串行连发 N 次，测请求/秒；
//   3. 大 payload：echo-big 返回 1MB，测单次传输时间（共享内存零拷贝 vs 管道字节流）。
//
// 运行：mcp-client-ipc.exe（会自动 spawn 两个 server 子进程）

#include <nlohmann/json.hpp>

#include "ipc_transport.h"

#include <chrono>
#include <cstdio>
#include <cstring>
#include <string>

#include <windows.h>

using json = nlohmann::json;

// ==================== 工具：构造 JSON-RPC 请求 ====================
static std::string makeReq(int id, const std::string& method, json params) {
    json req = {{"jsonrpc", "2.0"}, {"id", id}, {"method", method}, {"params", params}};
    return req.dump();
}

// ==================== 传输实现 1：IPC（命名管道 + 共享内存） ====================
struct IpcClient {
    HANDLE hPipe = INVALID_HANDLE_VALUE;
    HANDLE hMap = nullptr;
    char* shm = nullptr;

    // 连命名管道（带重试：等 server 完成 CreateNamedPipe）
    bool connect() {
        for (int i = 0; i < 50; ++i) {
            hPipe = CreateFileW(PIPE_NAME, GENERIC_READ | GENERIC_WRITE, 0, nullptr,
                                OPEN_EXISTING, 0, nullptr);
            if (hPipe != INVALID_HANDLE_VALUE) break;
            Sleep(100);
        }
        if (hPipe == INVALID_HANDLE_VALUE) return false;

        // 打开共享内存（server 已创建）
        hMap = OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, SHM_NAME);
        if (hMap == nullptr) { CloseHandle(hPipe); return false; }
        shm = static_cast<char*>(MapViewOfFile(hMap, FILE_MAP_ALL_ACCESS, 0, 0, 0));
        if (shm == nullptr) { CloseHandle(hMap); CloseHandle(hPipe); return false; }
        return true;
    }

    // 发请求：写共享内存 → 管道发信令 → 阻塞等响应信令 → 读共享内存
    std::string request(const std::string& req) {
        std::memcpy(shm, req.data(), req.size());
        CtrlMsg m{1, static_cast<DWORD>(req.size())};
        DWORD written = 0;
        WriteFile(hPipe, &m, sizeof(m), &written, nullptr);

        CtrlMsg r{};
        DWORD readBytes = 0;
        ReadFile(hPipe, &r, sizeof(r), &readBytes, nullptr);
        return std::string(shm, r.size);
    }

    ~IpcClient() {
        if (shm) UnmapViewOfFile(shm);
        if (hMap) CloseHandle(hMap);
        if (hPipe != INVALID_HANDLE_VALUE) CloseHandle(hPipe);
    }
};

// ==================== 传输实现 2：stdio（手搓管道 + CreateProcess） ====================
// 等价于 Node 里 spawn + stdin/stdout 管道。这里手搓，便于和 IPC 公平对比。
struct StdioClient {
    HANDLE hIn = nullptr;   // 写端（child stdin）
    HANDLE hOut = nullptr;  // 读端（child stdout）
    HANDLE hProc = nullptr;

    bool start(const wchar_t* exe) {
        // 句柄必须「可继承」，否则 CreateProcess(bInheritHandles=TRUE) 无法把
        // stdin/stdout 管道传给子进程 —— 这是 CreatePipe 最常见的坑。
        SECURITY_ATTRIBUTES sa{};
        sa.nLength = sizeof(sa);
        sa.bInheritHandle = TRUE;

        HANDLE inRead = nullptr, inWrite = nullptr;
        HANDLE outRead = nullptr, outWrite = nullptr;
        if (!CreatePipe(&inRead, &inWrite, &sa, 0)) return false;
        if (!CreatePipe(&outRead, &outWrite, &sa, 0)) return false;

        // stderr 丢弃到 NUL，让 benchmark 输出干净
        HANDLE hNul = CreateFileW(L"NUL", GENERIC_WRITE, 0, &sa, OPEN_EXISTING, 0, nullptr);

        STARTUPINFOW si{};
        si.cb = sizeof(si);
        si.dwFlags = STARTF_USESTDHANDLES;
        si.hStdInput = inRead;
        si.hStdOutput = outWrite;
        si.hStdError = hNul;

        PROCESS_INFORMATION pi{};
        BOOL ok = CreateProcessW(exe, nullptr, nullptr, nullptr, TRUE,
                                 0, nullptr, nullptr, &si, &pi);
        CloseHandle(inRead);
        CloseHandle(outWrite);
        if (hNul) CloseHandle(hNul);
        if (!ok) return false;

        hIn = inWrite;
        hOut = outRead;
        hProc = pi.hProcess;
        return true;
    }

    std::string request(const std::string& req) {
        std::string line = req + "\n";
        DWORD written = 0;
        WriteFile(hIn, line.data(), static_cast<DWORD>(line.size()), &written, nullptr);

        std::string resp;
        char buf[4096];
        while (resp.find('\n') == std::string::npos) {
            DWORD n = 0;
            if (!ReadFile(hOut, buf, sizeof(buf), &n, nullptr) || n == 0) break;
            resp.append(buf, n);
        }
        while (!resp.empty() && (resp.back() == '\n' || resp.back() == '\r')) resp.pop_back();
        return resp;
    }

    ~StdioClient() {
        if (hIn) CloseHandle(hIn);
        if (hOut) CloseHandle(hOut);
        if (hProc) CloseHandle(hProc);
    }
};

// ==================== 辅助：spawn IPC server（无窗口，日志丢弃） ====================
static HANDLE spawnIpcServer(const wchar_t* exe) {
    SECURITY_ATTRIBUTES sa{};
    sa.nLength = sizeof(sa);
    sa.bInheritHandle = TRUE;

    HANDLE hNul = CreateFileW(L"NUL", GENERIC_READ | GENERIC_WRITE, 0, &sa,
                              OPEN_EXISTING, 0, nullptr);
    STARTUPINFOW si{};
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdInput = hNul;
    si.hStdOutput = hNul;
    si.hStdError = hNul;

    PROCESS_INFORMATION pi{};
    BOOL ok = CreateProcessW(exe, nullptr, nullptr, nullptr, TRUE,
                             CREATE_NO_WINDOW, nullptr, nullptr, &si, &pi);
    if (hNul) CloseHandle(hNul);
    if (!ok) return nullptr;
    CloseHandle(pi.hThread);
    return pi.hProcess;
}

// ==================== 计时辅助 ====================
static double nowMs() {
    using namespace std::chrono;
    return duration<double, std::milli>(steady_clock::now().time_since_epoch()).count();
}

// ==================== benchmark ====================
int main() {
    SetConsoleOutputCP(CP_UTF8);

    const wchar_t* stdioExe = L"..\\mcp-server\\mcp-server.exe";
    const wchar_t* ipcExe = L"..\\mcp-server-ipc\\mcp-server-ipc.exe";

    std::printf("=== MCP 传输层性能对比：stdio vs IPC（命名管道+共享内存） ===\n\n");

    // 1. 启动两个 server
    std::printf("[bench] 启动 stdio server 子进程...\n");
    StdioClient stdio;
    if (!stdio.start(stdioExe)) { std::printf("[bench] 启动 stdio server 失败\n"); return 1; }

    std::printf("[bench] 启动 IPC server 子进程...\n");
    HANDLE ipcProc = spawnIpcServer(ipcExe);
    if (!ipcProc) { std::printf("[bench] 启动 IPC server 失败\n"); return 1; }

    IpcClient ipc;
    if (!ipc.connect()) { std::printf("[bench] 连接 IPC server 失败\n"); return 1; }
    std::printf("[bench] 两个 server 就绪\n\n");

    // 2. 功能验证：tools/list
    {
        const std::string req = makeReq(1, "tools/list", json::object());
        const std::string r1 = stdio.request(req);
        const std::string r2 = ipc.request(req);
        auto count = [](const std::string& s) {
            auto j = json::parse(s);
            return j["result"]["tools"].size();
        };
        std::printf("[验证] stdio tools/list 返回 %zu 个工具\n", count(r1));
        std::printf("[验证] IPC   tools/list 返回 %zu 个工具\n\n", count(r2));
    }

    // 3. 维度 1：往返延迟（calculator，计算≈0）
    {
        const int N = 1000;
        const std::string req = makeReq(2, "tools/call",
            {{"name", "calculator"}, {"arguments", {{"a", 6}, {"b", 7}, {"op", "mul"}}}});

        // 预热
        stdio.request(req);
        ipc.request(req);

        double t0 = nowMs();
        for (int i = 0; i < N; ++i) stdio.request(req);
        double stdioMs = (nowMs() - t0) / N;

        t0 = nowMs();
        for (int i = 0; i < N; ++i) ipc.request(req);
        double ipcMs = (nowMs() - t0) / N;

        std::printf("[延迟] calculator 单次往返平均（%d 次）\n", N);
        std::printf("        stdio : %.3f ms\n", stdioMs);
        std::printf("        IPC   : %.3f ms\n", ipcMs);
        std::printf("        加速   : %.2fx\n\n", stdioMs / ipcMs);
    }

    // 4. 维度 2：吞吐（calculator 串行连发）
    {
        const int N = 10000;
        const std::string req = makeReq(3, "tools/call",
            {{"name", "calculator"}, {"arguments", {{"a", 6}, {"b", 7}, {"op", "mul"}}}});

        double t0 = nowMs();
        for (int i = 0; i < N; ++i) stdio.request(req);
        double stdioMs = nowMs() - t0;
        double stdioRps = N / (stdioMs / 1000.0);

        t0 = nowMs();
        for (int i = 0; i < N; ++i) ipc.request(req);
        double ipcMs = nowMs() - t0;
        double ipcRps = N / (ipcMs / 1000.0);

        std::printf("[吞吐] calculator 串行 %d 次\n", N);
        std::printf("        stdio : %7.1f req/s（%.1f ms）\n", stdioRps, stdioMs);
        std::printf("        IPC   : %7.1f req/s（%.1f ms）\n", ipcRps, ipcMs);
        std::printf("        加速   : %.2fx\n\n", ipcRps / stdioRps);
    }

    // 5. 维度 3：大 payload（echo-big 1MB）
    {
        const int MB = 1024 * 1024;
        const int N = 10;
        const std::string req = makeReq(4, "tools/call",
            {{"name", "echo-big"}, {"arguments", {{"size", MB}}}});

        // 预热
        stdio.request(req);
        ipc.request(req);

        double t0 = nowMs();
        for (int i = 0; i < N; ++i) stdio.request(req);
        double stdioMs = (nowMs() - t0) / N;

        t0 = nowMs();
        for (int i = 0; i < N; ++i) ipc.request(req);
        double ipcMs = (nowMs() - t0) / N;

        std::printf("[大payload] echo-big 返回 1MB 单次平均（%d 次）\n", N);
        std::printf("        stdio : %.3f ms（%.1f MB/s）\n", stdioMs, MB / 1024.0 / 1024.0 / (stdioMs / 1000.0));
        std::printf("        IPC   : %.3f ms（%.1f MB/s）\n", ipcMs, MB / 1024.0 / 1024.0 / (ipcMs / 1000.0));
        std::printf("        加速   : %.2fx\n\n", stdioMs / ipcMs);
    }

    // 6. 清理：通知 IPC server 结束
    {
        CtrlMsg end{0, 0};
        DWORD written = 0;
        WriteFile(ipc.hPipe, &end, sizeof(end), &written, nullptr);
    }
    if (ipcProc) {
        WaitForSingleObject(ipcProc, 2000);
        CloseHandle(ipcProc);
    }
    std::printf("[bench] 完成\n");
    return 0;
}
