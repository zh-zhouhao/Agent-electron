#include "transport/windows_clients.h"
#include "transport/windows_ipc_protocol.h"

#include <cstring>
#include <stdexcept>

namespace mcp {
namespace {

void closeHandle(HANDLE handle) {
    if (handle && handle != INVALID_HANDLE_VALUE) CloseHandle(handle);
}

void finishChild(HANDLE process) {
    if (!process) return;
    if (WaitForSingleObject(process, 2000) == WAIT_TIMEOUT) {
        TerminateProcess(process, 1);
    }
    CloseHandle(process);
}

SECURITY_ATTRIBUTES inheritedHandles() {
    SECURITY_ATTRIBUTES attributes{};
    attributes.nLength = sizeof(attributes);
    attributes.bInheritHandle = TRUE;
    return attributes;
}

// 启动已接好标准句柄的子进程，调用方持有返回的进程句柄。
HANDLE startChild(const wchar_t* executable, HANDLE input, HANDLE output, HANDLE error) {
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdInput = input;
    startup.hStdOutput = output;
    startup.hStdError = error;

    PROCESS_INFORMATION process{};
    if (!CreateProcessW(executable, nullptr, nullptr, nullptr, TRUE,
                        CREATE_NO_WINDOW, nullptr, nullptr, &startup, &process)) {
        return nullptr;
    }
    CloseHandle(process.hThread);
    return process.hProcess;
}

bool writeBytes(HANDLE handle, const void* data, DWORD size) {
    DWORD written = 0;
    return WriteFile(handle, data, size, &written, nullptr) && written == size;
}

} // namespace

bool StdioClient::start(const wchar_t* executable) {
    // 1. 创建请求和响应管道。仅子进程使用的管道端允许继承。
    auto attributes = inheritedHandles();
    HANDLE childInput = nullptr;
    HANDLE childOutput = nullptr;
    if (!CreatePipe(&childInput, &input_, &attributes, 0)) return false;
    if (!CreatePipe(&output_, &childOutput, &attributes, 0)) {
        closeHandle(childInput);
        return false;
    }

    const bool configured = SetHandleInformation(input_, HANDLE_FLAG_INHERIT, 0)
        && SetHandleInformation(output_, HANDLE_FLAG_INHERIT, 0);

    // 2. 重定向调试日志，并关闭父进程持有的子进程侧管道端。
    if (configured) {
        const HANDLE nul = CreateFileW(L"NUL", GENERIC_WRITE, 0, &attributes,
                                       OPEN_EXISTING, 0, nullptr);
        if (nul != INVALID_HANDLE_VALUE) {
            process_ = startChild(executable, childInput, childOutput, nul);
            CloseHandle(nul);
        }
    }
    closeHandle(childInput);
    closeHandle(childOutput);
    return process_ != nullptr;
}

std::string StdioClient::request(const std::string& payload) const {
    // 1. 以 LF 结束请求行。基准测试按一问一答的顺序执行。
    const std::string line = payload + '\n';
    if (!writeBytes(input_, line.data(), static_cast<DWORD>(line.size()))) {
        throw std::runtime_error("stdio 请求写入失败");
    }

    // 2. 累积响应直到收到完整行，每次只在新读到的字节里查找换行。
    std::string response;
    char buffer[4096];
    while (true) {
        DWORD size = 0;
        if (!ReadFile(output_, buffer, sizeof(buffer), &size, nullptr) || size == 0) {
            throw std::runtime_error("stdio 响应读取失败");
        }
        response.append(buffer, size);
        if (std::memchr(buffer, '\n', size)) break;
    }
    while (!response.empty() && (response.back() == '\n' || response.back() == '\r')) {
        response.pop_back();
    }
    return response;
}

StdioClient::~StdioClient() {
    // 关闭写端通知服务端 EOF，再等待子进程结束。
    closeHandle(input_);
    closeHandle(output_);
    finishChild(process_);
}

bool IpcClient::start(const wchar_t* executable) {
    // 1. 启动服务，将基准测试中的服务端日志重定向到 NUL。
    auto attributes = inheritedHandles();
    const HANDLE nul = CreateFileW(L"NUL", GENERIC_READ | GENERIC_WRITE, 0, &attributes,
                                   OPEN_EXISTING, 0, nullptr);
    if (nul == INVALID_HANDLE_VALUE) return false;
    process_ = startChild(executable, nul, nul, nul);
    CloseHandle(nul);
    if (!process_) return false;

    // 2. 等待命名管道就绪。
    for (int i = 0; i < 50; ++i) {
        pipe_ = CreateFileW(PIPE_NAME, GENERIC_READ | GENERIC_WRITE, 0, nullptr,
                            OPEN_EXISTING, 0, nullptr);
        if (pipe_ != INVALID_HANDLE_VALUE) break;
        Sleep(100);
    }
    if (pipe_ == INVALID_HANDLE_VALUE) return false;

    // 3. 打开服务端创建的共享内存映射。
    mapping_ = OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, SHM_NAME);
    if (!mapping_) return false;
    shared_ = static_cast<char*>(MapViewOfFile(mapping_, FILE_MAP_ALL_ACCESS, 0, 0, SHM_SIZE));
    return shared_ != nullptr;
}

std::string IpcClient::request(const std::string& payload) const {
    // 1. 写入共享内存，再通过命名管道通知服务端读取。
    if (payload.empty() || payload.size() > SHM_SIZE) {
        throw std::runtime_error("IPC 请求长度超出共享内存范围");
    }
    std::memcpy(shared_, payload.data(), payload.size());
    const CtrlMsg request{1, static_cast<DWORD>(payload.size())};
    if (!writeBytes(pipe_, &request, sizeof(request))) {
        throw std::runtime_error("IPC 请求信令写入失败");
    }

    // 2. 读取响应信令，按其长度从映射区取回正文。
    CtrlMsg response{};
    DWORD read = 0;
    if (!ReadFile(pipe_, &response, sizeof(response), &read, nullptr)
        || read != sizeof(response) || response.cmd != 1
        || response.size == 0 || response.size > SHM_SIZE) {
        throw std::runtime_error("IPC 响应信令无效或连接已断开");
    }
    return std::string(shared_, response.size);
}

IpcClient::~IpcClient() {
    if (shared_) {
        const CtrlMsg end{0, 0};
        writeBytes(pipe_, &end, sizeof(end));
        UnmapViewOfFile(shared_);
    }
    closeHandle(pipe_);
    closeHandle(mapping_);
    finishChild(process_);
}

} // namespace mcp
