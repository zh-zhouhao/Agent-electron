#pragma once

#include <windows.h>

namespace mcp {

// 命名管道：duplex 双向、message 模式（读一次 = 一个完整消息）
const wchar_t* const PIPE_NAME = L"\\\\.\\pipe\\mcp_ipc_pipe";

// 共享内存：单块，同一时刻只有一个方向在途（请求或响应），
// 由命名管道的阻塞 ReadFile/WriteFile 天然串行化。
const wchar_t* const SHM_NAME = L"Local\\mcp_ipc_shm";
const DWORD SHM_SIZE = 64u * 1024u * 1024u; // 64 MiB，包含完整 JSON 消息

// 信令消息：命名管道里传的结构体（固定 8 字节）
struct CtrlMsg {
    DWORD cmd;   // 1=数据就绪，0=结束
    DWORD size;  // 共享内存中 payload 的字节数
};

} // namespace mcp
