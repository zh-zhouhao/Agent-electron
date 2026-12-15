// ipc_transport.h —— IPC 传输层的公共定义（命名管道 + 共享内存）
//
// 这是「高性能底座」的传输层实现之二：把 stdio 换成 Windows 原生 IPC。
//
// 经典分工（呼应 d:\study\ipc）：
//   - 命名管道 = 控制/信令通道：传「数据已就绪 + 长度」这种小信号
//   - 共享内存 = 数据通道：承载真正的 JSON-RPC payload（零拷贝）
//
// 为什么比 stdio 更快？
//   1. 共享内存零拷贝：两个进程读写同一块物理页，不走管道字节流；
//   2. 命名管道 message 模式：WriteFile 一次 = 一个完整消息，有天然边界，
//      不用像 stdio 那样逐字节拼行、split('\n')；
//   3. 双向全双工：请求/响应用同一个管道，比 stdin/stdout 两个单向流更灵活。
//
// 传输协议（本层自定的「小协议」，上层 JSON-RPC 无感知）：
//   CtrlMsg { cmd, size }：
//     cmd  = 1  → payload 已写入共享内存，size 为字节数
//     cmd  = 0  → 结束
//   payload  → 就是上层 handle() 的输入/输出 JSON 字符串

#pragma once

#include <windows.h>

// 命名管道：duplex 双向、message 模式（读一次 = 一个完整消息）
const wchar_t* const PIPE_NAME = L"\\\\.\\pipe\\mcp_ipc_pipe";

// 共享内存：单块，同一时刻只有一个方向在途（请求或响应），
// 由命名管道的阻塞 ReadFile/WriteFile 天然串行化。
const wchar_t* const SHM_NAME = L"Local\\mcp_ipc_shm";
const DWORD SHM_SIZE = 64u * 1024u * 1024u; // 64MB，与 echo-big 上限对齐

// 信令消息：命名管道里传的结构体（固定 8 字节）
struct CtrlMsg {
    DWORD cmd;   // 1=数据就绪，0=结束
    DWORD size;  // 共享内存中 payload 的字节数
};
