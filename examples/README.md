# MCP 联调示例

从项目根目录执行 `npm run native:build` 构建 [C++ 服务](../native/mcp-server/README.md)。示例与开发版客户端共用 [路径查找规则](../src/main/infrastructure/config/mcp-server-path.ts)，默认无需填写本机绝对路径。若需指定其他可执行文件，设置 `MCP_CPP_EXE` 或本地配置中的 `mcpCppExe`。

- `npm run mcp:cpp` 运行 [test-cpp.ts](mcp/test-cpp.ts)，验证工具发现和调用。
- `npm run bench` 运行 [benchmark.ts](mcp/benchmark.ts)，对比 TypeScript 与 C++ MCP 服务的素数计算和 stdio 往返耗时。
