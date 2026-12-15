# MCP 联调示例

将 `config/app.config.local.json` 中的 `mcpCppExe` 设为 C++ 服务的可执行文件路径，然后从项目根目录运行。

- `npm run mcp:cpp` 运行 [test-cpp.ts](mcp/test-cpp.ts)，验证工具发现和调用。
- `npm run bench` 运行 [benchmark.ts](mcp/benchmark.ts)，对比 TypeScript 与 C++ MCP 服务的素数计算和 stdio 往返耗时。
