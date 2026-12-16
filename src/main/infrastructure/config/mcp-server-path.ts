import { statSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { appConfig } from './app-config'

/** Electron 与独立的 TypeScript 示例共用查找规则，避免开发时各自写死编译目录。 */
export function resolveMcpServer(root: string, packaged: boolean): string | undefined {
  // 1. 兼容已有配置键和外部 C++ 工程目录。
  const name = process.platform === 'win32' ? 'mcp-server.exe' : 'mcp-server'
  const configured = [process.env.MCP_CPP_EXE?.trim(), appConfig.mcpCppExe.trim()]
  const project = process.env.MCP_CPP_PROJECT_DIR || join(root, 'native', 'mcp-server')

  // 2. 安装版优先加载随包的程序。开发时优先加载显式配置，再检查源码构建和暂存目录。
  const candidates = packaged
    ? [join(root, 'native', name), ...configured]
    : [
        ...configured,
        join(project, 'build', 'exe', 'mcp-server', name),
        join(root, '.packaging', 'native', name)
      ]
  for (const candidate of candidates) {
    if (!candidate) continue
    const path = resolve(candidate)
    try {
      if (statSync(path).isFile()) return path
    } catch {
      // 旧配置指向已移动或不可访问的目录，继续尝试下一处。
    }
  }
  // 3. 无 C++ 程序时，桌面端仍可使用知识库、Skill 和普通聊天。
  return undefined
}
