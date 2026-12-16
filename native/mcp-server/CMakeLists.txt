cmake_minimum_required(VERSION 3.15)
project(McpServer LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Windows 下用 UTF-8 编译源码中的中文日志与工具描述。
if(MSVC)
    add_compile_options(/utf-8)
endif()

# Electron 打包脚本、测试脚本和基准程序共用固定的可执行文件布局。
function(configure_mcp_executable target)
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
endfunction()

# 协议和工具共享同一份实现，两种服务端各自负责传输。
add_library(mcp-core STATIC
    src/protocol/mcp_server.cpp
    src/tools/builtin_tools.cpp
)
target_include_directories(mcp-core PUBLIC src third_party)

add_executable(mcp-server
    src/apps/stdio_server_main.cpp
    src/transport/stdio_server.cpp
)
target_link_libraries(mcp-server PRIVATE mcp-core)
configure_mcp_executable(mcp-server)

if(WIN32)
    add_executable(mcp-server-ipc
        src/apps/windows_ipc_server_main.cpp
        src/transport/windows_ipc_server.cpp
    )
    target_link_libraries(mcp-server-ipc PRIVATE mcp-core)
    configure_mcp_executable(mcp-server-ipc)

    add_executable(mcp-client-ipc
        src/apps/transport_benchmark_main.cpp
        src/benchmark/transport_benchmark.cpp
        src/transport/windows_clients.cpp
    )
    target_include_directories(mcp-client-ipc PRIVATE src third_party)
    add_dependencies(mcp-client-ipc mcp-server mcp-server-ipc)
    configure_mcp_executable(mcp-client-ipc)
endif()
