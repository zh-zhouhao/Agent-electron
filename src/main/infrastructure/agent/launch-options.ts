import { app } from 'electron'
import { existsSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { appConfig } from '../config/app-config'

interface LaunchOptions {
  executable: string
  args: string[]
  cwd: string
  env: NodeJS.ProcessEnv
}

/** 只继承运行所需的配置，避免把开发机上其它服务的密钥带入 Agent。 */
function childEnvironment(): NodeJS.ProcessEnv {
  const allowed = [
    'PATH',
    'SYSTEMROOT',
    'WINDIR',
    'COMSPEC',
    'PATHEXT',
    'TEMP',
    'TMP',
    'TMPDIR',
    'HOME',
    'USERPROFILE',
    'LOCALAPPDATA',
    'APPDATA',
    'LANG',
    'LC_ALL',
    'HTTPS_PROXY',
    'HTTP_PROXY',
    'NO_PROXY',
    'SSL_CERT_FILE',
    'SSL_CERT_DIR',
    'DEEPSEEK_MODEL',
    'DEEPSEEK_BASE_URL',
    'MCP_REMOTE_URL',
    'MCP_REMOTE_TOKEN',
    'KNOWLEDGE_API_URL',
    'KNOWLEDGE_API_TOKEN',
    'KNOWLEDGE_WORKSPACE_ID',
    'AGENT_REFLECTION'
  ]
  return Object.fromEntries(
    Object.entries(process.env).filter(([key]) => allowed.includes(key.toUpperCase()))
  )
}

/** 在启动子进程前展开相对配置路径，保留它们相对于桌面客户端工作目录的含义。 */
function absoluteOverride(value: string | undefined): string {
  const path = value?.trim()
  return path ? resolve(path) : ''
}

/** 开发时运行 uv 创建的解释器，安装版使用随包分发的独立程序。 */
export function agentLaunchOptions(): LaunchOptions {
  // 1. 根据主程序位置定位资源。使用绝对路径，使快捷方式的启动目录不影响加载。
  const root = app.isPackaged ? process.resourcesPath : app.getAppPath()
  const windows = process.platform === 'win32'
  const cwd = join(root, 'agent')
  const executable = app.isPackaged
    ? join(cwd, windows ? 'desktop-agent.exe' : 'desktop-agent')
    : join(cwd, '.venv', windows ? 'Scripts/python.exe' : 'bin/python')
  if (!existsSync(executable)) {
    throw new Error(
      app.isPackaged ? '安装包缺少 Agent，请重新安装。' : '请先在项目根目录运行 npm run agent:sync'
    )
  }

  // 2. 只传递宿主目录与覆盖配置，本地 MCP 的候选路径和查找顺序由 Python 决定。
  const agentRoot = app.isPackaged ? { AGENT_RESOURCES_DIR: root } : { AGENT_PROJECT_DIR: root }

  // 3. VS Code 联合调试时，从调试入口等待附加，便于在 Agent 初始化前命中断点。
  const debugAgent = !app.isPackaged && process.env.AGENT_DEBUG === '1'
  const sourceArgs = debugAgent
    ? ['-u', '-X', 'frozen_modules=off', '-m', 'desktop_agent.debug_entry']
    : ['-u', '-m', 'desktop_agent']

  // 4. 密钥不写入命令行。用户数据放在可写目录，安装目录只存程序和随包资源。
  const dataDir = app.getPath('userData')
  return {
    executable,
    args: app.isPackaged ? [] : sourceArgs,
    cwd,
    env: {
      ...childEnvironment(),
      ...agentRoot,
      PYTHONUTF8: '1',
      AGENT_DATA_DIR: dataDir,
      DEEPSEEK_API_KEY: process.env.DEEPSEEK_API_KEY?.trim() || appConfig.deepseekApiKey.trim(),
      KNOWLEDGE_API_URL: process.env.KNOWLEDGE_API_URL?.trim() || appConfig.knowledgeApiUrl.trim(),
      KNOWLEDGE_API_TOKEN:
        process.env.KNOWLEDGE_API_TOKEN?.trim() || appConfig.knowledgeApiToken.trim(),
      KNOWLEDGE_WORKSPACE_ID:
        process.env.KNOWLEDGE_WORKSPACE_ID?.trim() || appConfig.knowledgeWorkspaceId.trim(),
      SKILLS_DIR: resolve(process.env.SKILLS_DIR || join(app.isPackaged ? root : cwd, 'skills')),
      MCP_CPP_EXE: absoluteOverride(process.env.MCP_CPP_EXE),
      MCP_CPP_CONFIG_EXE: absoluteOverride(appConfig.mcpCppExe),
      MCP_CPP_PROJECT_DIR: absoluteOverride(process.env.MCP_CPP_PROJECT_DIR),
      MCP_FILES_ROOT: resolve(process.env.MCP_FILES_ROOT || join(dataDir, 'mcp-files'))
    }
  }
}
