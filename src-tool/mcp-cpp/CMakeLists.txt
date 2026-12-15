cmake_minimum_required(VERSION 3.15)
project(McpCpp LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Keep executable paths identical for single-config generators (Ninja) and
# multi-config generators (Visual Studio).  The JS smoke tests and the IPC
# benchmark both rely on these stable paths.
function(configure_mcp_target target)
    target_include_directories(${target} PRIVATE include)

    set(runtime_dir "${CMAKE_BINARY_DIR}/exe/${target}")
    set_target_properties(${target} PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY "${runtime_dir}"
    )

    foreach(config Debug Release RelWithDebInfo MinSizeRel)
        string(TOUPPER "${config}" config_upper)
        set_target_properties(${target} PROPERTIES
            "RUNTIME_OUTPUT_DIRECTORY_${config_upper}" "${runtime_dir}"
        )
    endforeach()

    # MSVC 下指定 /utf-8，避免中文注释/字符串触发 C4819 警告
    if(MSVC)
        target_compile_options(${target} PRIVATE /utf-8)
    endif()
endfunction()

add_executable(mcp-server src/mcp_server.cpp)
configure_mcp_target(mcp-server)

message(STATUS "Added executable: mcp-server")

# ---- IPC 版 MCP Server（命名管道 + 共享内存传输）----
add_executable(mcp-server-ipc src/mcp_server_ipc.cpp)
configure_mcp_target(mcp-server-ipc)
message(STATUS "Added executable: mcp-server-ipc")

# ---- IPC 客户端 + benchmark（对比 stdio vs IPC）----
add_executable(mcp-client-ipc src/mcp_client_ipc.cpp)
configure_mcp_target(mcp-client-ipc)
message(STATUS "Added executable: mcp-client-ipc")
