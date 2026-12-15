#pragma once

#include <windows.h>

#include <string>

namespace mcp {

// 基准测试客户端。启动服务，并通过标准输入输出进行逐行请求。
class StdioClient {
public:
    StdioClient() = default;
    StdioClient(const StdioClient&) = delete;
    StdioClient& operator=(const StdioClient&) = delete;
    ~StdioClient();

    bool start(const wchar_t* executable);
    std::string request(const std::string& payload) const;

private:
    HANDLE input_ = nullptr;
    HANDLE output_ = nullptr;
    HANDLE process_ = nullptr;
};

// 基准测试客户端。命名管道传信令，共享内存传正文。
class IpcClient {
public:
    IpcClient() = default;
    IpcClient(const IpcClient&) = delete;
    IpcClient& operator=(const IpcClient&) = delete;
    ~IpcClient();

    bool start(const wchar_t* executable);
    std::string request(const std::string& payload) const;

private:
    HANDLE pipe_ = INVALID_HANDLE_VALUE;
    HANDLE mapping_ = nullptr;
    HANDLE process_ = nullptr;
    char* shared_ = nullptr;
};

} // namespace mcp
