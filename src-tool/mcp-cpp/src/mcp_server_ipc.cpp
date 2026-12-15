// mcp_server_ipc.cpp —— C++ 手搓 MCP Server（IPC 传输版：命名管道 + 共享内存）
//
// 这是「高性能底座」的传输层实现之二。协议层（mcp_core.h 的 handle()）
// 与 stdio 版一字不差，变的只是「传输层」：从 stdin/stdout 换成
// 命名管道（信令）+ 共享内存（数据）。
//
// 对应关系：
//   mcp_core.h 的 handle()        <->  与 stdio 版完全同一个函数
//   本文件的 IPC 主循环            <->  与 stdio 版 stdio 循环「对等」，但更快
//
// 主循环逻辑：
//   1. ReadFile(管道) 等客户端发来 CtrlMsg{cmd=1,size}
//   2. 从共享内存读出 size 字节的 JSON 请求
//   3. handle(json) → 得到 JSON 响应
//   4. 把响应写回共享内存，WriteFile(管道) 发 CtrlMsg{cmd=1,size} 通知客户端
//
// 日志（std::cerr）在本程序里直接打到控制台 —— 因为它是独立进程，
// 不再有「stdout 被协议占用」的限制，但为保持习惯仍走 cerr。

#include "mcp_core.h"
#include "ipc_transport.h"

#include <cstdio>
#include <cstring>

int main() {
    SetConsoleOutputCP(CP_UTF8);

    // ---- 1. 创建共享内存（服务端负责创建）----
    HANDLE hMap = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE,
                                     0, SHM_SIZE, SHM_NAME);
    if (hMap == nullptr) {
        std::printf("[server-ipc] 创建共享内存失败，错误码：%lu\n", GetLastError());
        return 1;
    }
    char* shm = static_cast<char*>(MapViewOfFile(hMap, FILE_MAP_ALL_ACCESS, 0, 0, SHM_SIZE));
    if (shm == nullptr) {
        std::printf("[server-ipc] 映射共享内存失败，错误码：%lu\n", GetLastError());
        CloseHandle(hMap);
        return 1;
    }
    std::printf("[server-ipc] 共享内存已创建：%ls（%u 字节）\n", SHM_NAME, SHM_SIZE);

    // ---- 2. 创建命名管道（服务端负责创建，等客户端连接）----
    HANDLE hPipe = CreateNamedPipeW(
        PIPE_NAME,
        PIPE_ACCESS_DUPLEX,                                   // 双向
        PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT, // message 模式
        1,            // 1 个实例
        4096, 4096,   // 输入/输出缓冲
        0, nullptr);
    if (hPipe == INVALID_HANDLE_VALUE) {
        std::printf("[server-ipc] 创建命名管道失败，错误码：%lu\n", GetLastError());
        UnmapViewOfFile(shm);
        CloseHandle(hMap);
        return 1;
    }
    std::printf("[server-ipc] 命名管道已创建：%ls，等待客户端连接...\n", PIPE_NAME);

    if (!ConnectNamedPipe(hPipe, nullptr)) {
        std::printf("[server-ipc] 等待连接失败，错误码：%lu\n", GetLastError());
        CloseHandle(hPipe);
        UnmapViewOfFile(shm);
        CloseHandle(hMap);
        return 1;
    }
    std::printf("[server-ipc] 客户端已连接\n");

    // ---- 3. 注册工具（与 stdio 版同一份，协议层复用）----
    registerAllTools();
    std::printf("[server-ipc] 已注册工具，进入服务循环...\n");

    // ---- 4. 主循环：收请求 → 处理 → 回响应 ----
    while (true) {
        CtrlMsg m{};
        DWORD readBytes = 0;
        if (!ReadFile(hPipe, &m, sizeof(m), &readBytes, nullptr) || readBytes != sizeof(m)) {
            break; // 客户端断开
        }

        if (m.cmd == 0) {
            std::printf("[server-ipc] 收到结束信号，退出\n");
            break;
        }
        if (m.cmd != 1 || m.size == 0 || m.size > SHM_SIZE) {
            std::printf("[server-ipc] 非法信令 cmd=%lu size=%lu\n", m.cmd, m.size);
            break;
        }

        // 从共享内存读请求 payload（零拷贝：直接读同一块物理内存）
        std::string req(shm, m.size);
        // 协议层处理（与 stdio 版完全同一个 handle）
        std::string resp = handle(req);

        // 把响应写回共享内存
        std::memcpy(shm, resp.data(), resp.size());
        CtrlMsg out{1, static_cast<DWORD>(resp.size())};
        DWORD written = 0;
        WriteFile(hPipe, &out, sizeof(out), &written, nullptr);
    }

    // ---- 5. 清理 ----
    UnmapViewOfFile(shm);
    CloseHandle(hMap);
    CloseHandle(hPipe);
    std::printf("[server-ipc] 服务端退出\n");
    return 0;
}
