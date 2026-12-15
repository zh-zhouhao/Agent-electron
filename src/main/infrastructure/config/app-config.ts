import { app } from 'electron'
import { existsSync, readFileSync } from 'fs'
import { resolve } from 'path'

// 独立 Node 联调脚本通过 require('electron') 时不会创建 Electron app 对象。
// 保留类型导入边界，并在运行时把该场景转换为普通 Node 配置读取。
const electronApp = typeof app === 'object' && app !== null ? app : null

export interface AppConfig {
  mcpCppExe: string
  deepseekApiKey: string
}

const EMPTY_CONFIG: AppConfig = {
  mcpCppExe: '',
  deepseekApiKey: ''
}

const DEFAULT_CONFIG_FILE = 'app.config.default.json'
const LOCAL_CONFIG_FILE = 'app.config.local.json'

/**
 * 开发时配置目录位于项目根目录的 config/。
 * 打包后优先读取 userData/config/，避免要求用户修改安装目录。
 */
function configRoots(): string[] {
  // 1. Electron 正常启动后使用 userData，保证安装版配置可写且按用户隔离。
  // 2. 独立运行 mcp:cpp、agent:cpp 等联调脚本时 app 尚未 ready，改用项目目录作为回退。
  // 3. 继续按默认配置、打包资源和开发目录的顺序查找，主程序行为保持不变。
  const userDataRoot = electronApp?.isReady() ? electronApp.getPath('userData') : process.cwd()
  const resourcesPath = (process as NodeJS.Process & { resourcesPath?: string }).resourcesPath
  const roots = [resolve(userDataRoot, 'config')]

  if (electronApp?.isPackaged) {
    if (resourcesPath) roots.push(resolve(resourcesPath, 'config'))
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
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error)
    throw new Error(`读取配置文件失败：${filePath}：${message}`, { cause: error })
  }

  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error(`配置文件必须是 JSON 对象：${filePath}`)
  }

  const source = raw as Record<string, unknown>
  const config: Partial<AppConfig> = {}

  for (const key of ['mcpCppExe', 'deepseekApiKey'] as const) {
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

export const appConfigPaths = Object.freeze({
  default: defaultConfigPath,
  local: localConfigPath
})
