import { existsSync, readFileSync, statSync } from 'node:fs'
import { join, resolve } from 'node:path'

/** 独立示例只读取工作区配置里的 MCP 路径。 */
function configuredExecutable(root: string): string | undefined {
  for (const name of ['app.config.local.json', 'app.config.default.json']) {
    const path = join(root, 'config', name)
    if (!existsSync(path)) continue
    try {
      const config = JSON.parse(readFileSync(path, 'utf-8')) as { mcpCppExe?: unknown }
      if (typeof config?.mcpCppExe === 'string') return config.mcpCppExe.trim()
    } catch {
      throw new Error(`无法读取示例的 MCP 配置，请检查 JSON 格式及权限：${path}`)
    }
  }
  return undefined
}

/** 两个示例直接连接 C++ 服务，通过工作区的构建产物或显式配置定位程序。 */
function requireLocalMcpServer(): string {
  // 1. npm 脚本从项目根目录执行，显式指定的路径优先。
  const root = process.cwd()
  const name = process.platform === 'win32' ? 'mcp-server.exe' : 'mcp-server'
  const project = process.env.MCP_CPP_PROJECT_DIR || join(root, 'native', 'mcp-server')
  const candidates = [
    process.env.MCP_CPP_EXE?.trim(),
    configuredExecutable(root),
    join(project, 'build', 'exe', 'mcp-server', name),
    join(root, '.packaging', 'native', name)
  ]
  // 2. 跳过失效的配置，使用找到的第一个普通文件。
  for (const candidate of candidates) {
    if (!candidate) continue
    const path = resolve(root, candidate)
    try {
      if (statSync(path).isFile()) return path
    } catch {
      continue
    }
  }
  throw new Error('未找到 MCP 服务，请先执行 npm run native:build 或配置 MCP_CPP_EXE')
}

export const CPP_EXE = requireLocalMcpServer()
