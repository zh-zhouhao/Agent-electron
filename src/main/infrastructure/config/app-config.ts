import { app } from 'electron'
import { existsSync, readFileSync } from 'fs'
import { resolve } from 'path'

export interface AppConfig {
  mcpCppExe: string
  deepseekApiKey: string
  knowledgeApiUrl: string
  knowledgeApiToken: string
  knowledgeWorkspaceId: string
}

const EMPTY_CONFIG: AppConfig = {
  mcpCppExe: '',
  deepseekApiKey: '',
  knowledgeApiUrl: '',
  knowledgeApiToken: '',
  knowledgeWorkspaceId: ''
}

const DEFAULT_CONFIG_FILE = 'app.config.default.json'
const LOCAL_CONFIG_FILE = 'app.config.local.json'

/**
 * 开发时配置目录位于项目根目录的 config/。
 * 打包后优先读取 userData/config/，避免要求用户修改安装目录。
 */
function configRoots(): string[] {
  // 1. Electron 正常启动后使用 userData，保证安装版配置可写且按用户隔离。
  const roots = [resolve(app.getPath('userData'), 'config')]

  // 2. 优先读用户目录，其次从当前运行方式对应的资源目录查找。
  if (app.isPackaged) {
    roots.push(resolve(process.resourcesPath, 'config'))
    // electron-vite 主进程产物位于 app.asar/out/main，向上两级是 app.asar。
    roots.push(resolve(__dirname, '../../config'))
  } else {
    roots.push(resolve(process.cwd(), 'config'), resolve(__dirname, '../../config'))
  }

  return [...new Set(roots)]
}

function findConfigFile(fileName: string): string | null {
  for (const root of configRoots()) {
    const filePath = resolve(root, fileName)
    if (existsSync(filePath)) return filePath
  }
  return null
}

function readConfigFile(filePath: string | null): Partial<AppConfig> {
  if (!filePath) return {}

  let raw: unknown
  try {
    raw = JSON.parse(readFileSync(filePath, 'utf-8')) as unknown
  } catch {
    // JSON 解析失败时原始错误可能含密钥片段，不输出配置内容。
    throw new Error(`读取配置文件失败，请检查 JSON 格式及权限：${filePath}`)
  }

  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error(`配置文件必须是 JSON 对象：${filePath}`)
  }

  const source = raw as Record<string, unknown>
  const config: Partial<AppConfig> = {}

  for (const key of [
    'mcpCppExe',
    'deepseekApiKey',
    'knowledgeApiUrl',
    'knowledgeApiToken',
    'knowledgeWorkspaceId'
  ] as const) {
    const value = source[key]
    if (value === undefined) continue
    if (typeof value !== 'string') {
      throw new Error(`配置项 ${key} 必须是字符串：${filePath}`)
    }
    config[key] = value
  }

  return config
}

const defaultConfigPath = findConfigFile(DEFAULT_CONFIG_FILE)
const localConfigPath = findConfigFile(LOCAL_CONFIG_FILE)

/** 本地配置覆盖默认配置；调用方负责校验自己依赖的配置项是否为空。 */
export const appConfig: Readonly<AppConfig> = Object.freeze({
  ...EMPTY_CONFIG,
  ...readConfigFile(defaultConfigPath),
  ...readConfigFile(localConfigPath)
})
