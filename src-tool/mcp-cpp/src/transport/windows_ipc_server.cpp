#include "transport/server_transport.h"
#include "protocol/mcp_server.h"
#include "transport/windows_ipc_protocol.h"

#include <cstdio>
#include <cstring>
#include <string>

namespace mcp {

int runWindowsIpcServer(const Server& server) {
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

    // CreateNamedPipeW 返回后，客户端可能已连接到管道。
    if (!ConnectNamedPipe(hPipe, nullptr) && GetLastError() != ERROR_PIPE_CONNECTED) {
        std::printf("[server-ipc] 等待连接失败，错误码：%lu\n", GetLastError());
        CloseHandle(hPipe);
        UnmapViewOfFile(shm);
        CloseHandle(hMap);
        return 1;
    }
    std::printf("[server-ipc] 客户端已连接\n");

    // 3. 管道通知数据已就绪，共享内存承载请求与响应正文。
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

        const std::string request(shm, m.size);
        const std::string response = server.handle(request);
        if (response.size() > SHM_SIZE) {
            std::printf("[server-ipc] 响应超出共享内存容量，结束连接\n");
            break;
        }

        // 先写响应正文，再通知客户端可以读取。
        std::memcpy(shm, response.data(), response.size());
        CtrlMsg out{1, static_cast<DWORD>(response.size())};
        DWORD written = 0;
        if (!WriteFile(hPipe, &out, sizeof(out), &written, nullptr) || written != sizeof(out)) {
            break;
        }
    }

    // 4. 释放映射和句柄。
    UnmapViewOfFile(shm);
    CloseHandle(hMap);
    CloseHandle(hPipe);
    std::printf("[server-ipc] 服务端退出\n");
    return 0;
}

} // namespace mcp
