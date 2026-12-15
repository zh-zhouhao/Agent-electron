import { app } from 'electron'
import { existsSync } from 'fs'
import { join } from 'path'
import { appConfig, appConfigPaths } from '../config/app-config'
import { MiniMcpClient } from './client/mini-mcp-client'
import { McpHub } from './hub/mcp-hub'
import { HttpTransport } from './transport/http-transport'
import { StdioTransport } from './transport/stdio-transport'

/** 主进程共享的 MCP Hub。首次聊天时创建，后续请求复用。 */
let hub: McpHub | null = null

/** 远程 MCP server 地址（可选；未设置则只连本地 C++ server） */
const REMOTE_URL = process.env.MCP_REMOTE_URL ?? ''

/** 按开发或安装环境选择可执行文件路径，并在启动子进程之前检查文件。 */
function resolveCppExecutable(): string {
  // 1. 准备本机配置路径和应用资源目录中的打包路径。
  const configured = appConfig.mcpCppExe.trim()
  const bundled = join(
    process.resourcesPath,
    'native',
    process.platform === 'win32' ? 'mcp-server.exe' : 'mcp-server'
  )
  // 2. 安装版优先使用随包发布的文件，开发版优先使用本机配置。
  const candidates = app.isPackaged ? [bundled, configured] : [configured, bundled]
  const executable = candidates.find((candidate) => candidate && existsSync(candidate))

  if (executable) return executable

  // 3. 两个路径都不可用时，给出对应环境的错误提示。
  throw new Error(
    app.isPackaged
      ? `安装包缺少 C++ MCP Server：${bundled}`
      : '缺少配置 mcpCppExe，或配置的文件不存在。请填写 config/app.config.local.json。'
  )
}

/** 组装本地和可选远程客户端，为 Agent 提供统一的工具入口。 */
export async function getMcpHub(): Promise<McpHub> {
  // 1. 已创建时直接复用，避免每轮聊天都启动 C++ 子进程。
  if (hub) {
    console.log('[McpHub] 复用已存在的 MCP Hub')
    return hub
  }

  const cppExe = resolveCppExecutable()

  hub = new McpHub()

  // 2. 启动本地 C++ Server，并按配置选择是否添加 HTTP Server。
  console.log('[McpHub] 本地配置文件:', appConfigPaths.local ?? '未找到')
  console.log('[McpHub] 启动本地 C++ MCP Server 子进程（stdio）:', cppExe)
  hub.registerServer('local-cpp', new MiniMcpClient(new StdioTransport(cppExe, [])))

  if (REMOTE_URL) {
    console.log('[McpHub] 连接远程 MCP Server（HTTP + SSE）:', REMOTE_URL)
    hub.registerServer('remote', new MiniMcpClient(new HttpTransport(REMOTE_URL)))
  }

  // 3. 在首次初始化返回前，聚合工具清单并准备按工具名查找的路由表。
  await hub.refreshTools()
  return hub
}

/** 读取 Hub 的工具清单，只返回名称，供展示和调试使用。 */
export async function listToolNames(): Promise<string[]> {
  const h = await getMcpHub()
  const { tools } = await h.listTools()
  return tools.map((t) => t.name)
}
