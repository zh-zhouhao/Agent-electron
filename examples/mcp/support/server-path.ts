import { resolveMcpServer } from '../../../src/main/infrastructure/config/mcp-server-path'

/** 两个示例都需要本机 C++ 程序，使用与开发版 Electron 一致的路径优先级。 */
function requireLocalMcpServer(): string {
  const executable = resolveMcpServer(process.cwd(), false)
  if (!executable)
    throw new Error('未找到 MCP 服务，请先执行 npm run native:build 或配置 MCP_CPP_EXE')
  return executable
}

export const CPP_EXE = requireLocalMcpServer()
