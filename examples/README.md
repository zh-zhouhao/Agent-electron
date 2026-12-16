# 独立开发示例

这些示例由各自的命令启动。正式客户端只加载聊天、会话和知识库接口，示例代码不随安装包发布。

## Electron 进程与线程

运行 `npm run example:electron` 打开[独立实验窗口](electron/README.md)，观察主进程计算和 Worker 计算对每秒推送的影响。运行 `npm run test:example:electron` 自动检查三个请求和定时推送。这个示例只需要 npm 依赖。

## MCP 联调与基准

从项目根目录执行 `npm run native:build` 构建 [C++ 服务](../native/mcp-server/README.md)。独立 TypeScript 示例通过 [server-path.ts](mcp/support/server-path.ts) 读取工作区构建产物。可以用 `MCP_CPP_EXE` 或项目本地配置中的 `mcpCppExe` 指定其他可执行文件。

- `npm run mcp:cpp` 运行 [test-cpp.ts](mcp/test-cpp.ts)，验证工具发现和调用。
- `npm run bench` 运行 [benchmark.ts](mcp/benchmark.ts)，对比 TypeScript 与 C++ MCP 服务的素数计算和 stdio 往返耗时。
