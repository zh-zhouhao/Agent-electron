# 联调示例

这里放不参与桌面应用运行的学习和验证入口。

- `mcp/test-agent.ts` 演示 TypeScript Agent 调用 TypeScript stdio MCP Server。
- `mcp/test-cpp.ts` 演示同一个 MCP Client 调用 C++ MCP Server。
- `mcp/test-cpp-agent.ts` 演示 Agent、MCP Client、stdio 和 C++ 工具的完整链路。
- `mcp/benchmark.ts` 对比 Node 与 C++ MCP Server 的传输和计算性能。

生产代码位于 `src/main`。示例通过 npm scripts 编译后运行，避免测试入口混入主进程业务层。
