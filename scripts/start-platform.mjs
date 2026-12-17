/* eslint-disable @typescript-eslint/explicit-function-return-type */
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import { existsSync, copyFileSync, readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const composeDir = join(root, 'server', 'compose')
const withApp = process.argv.includes('--with-app')
const sleep = (ms) => new Promise((resolvePromise) => setTimeout(resolvePromise, ms))

function dockerReady() {
  try {
    execFileSync('docker', ['info'], { stdio: 'ignore' })
    return true
  } catch {
    return false
  }
}

function findDockerDesktop() {
  if (process.platform === 'darwin') return 'Docker'
  if (process.platform !== 'win32') return null
  const candidates = [
    join(process.env.LOCALAPPDATA || '', 'Programs', 'DockerDesktop', 'Docker Desktop.exe'),
    join(process.env.ProgramFiles || '', 'Docker', 'Docker', 'Docker Desktop.exe')
  ]
  return candidates.find((candidate) => candidate && existsSync(candidate)) || null
}

async function ensureDocker() {
  if (dockerReady()) return
  console.log('[platform] Docker 引擎未运行，正在启动 Docker Desktop...')
  if (process.platform === 'darwin') {
    spawn('open', ['-a', 'Docker'], { stdio: 'ignore', detached: true }).unref()
  } else {
    const executable = findDockerDesktop()
    if (!executable) {
      throw new Error('未找到 Docker Desktop，请先安装并启动 Docker Desktop。')
    }
    spawn(executable, [], { stdio: 'ignore', detached: true }).unref()
  }
  for (let attempt = 0; attempt < 90; attempt += 1) {
    await sleep(2000)
    if (dockerReady()) {
      console.log('[platform] Docker 引擎已就绪。')
      return
    }
    if (attempt > 0 && attempt % 10 === 0) {
      console.log(`[platform] 等待 Docker 引擎启动中（${attempt * 2} 秒）...`)
    }
  }
  throw new Error('Docker 引擎启动超时，请打开 Docker Desktop 检查状态后重试。')
}

function ensureComposeEnv() {
  const envFile = join(composeDir, '.env')
  if (existsSync(envFile)) return
  const example = join(composeDir, '.env.example')
  if (!existsSync(example)) throw new Error('缺少 server/compose/.env 和 .env.example。')
  copyFileSync(example, envFile)
  console.warn('[platform] 已从 .env.example 创建 server/compose/.env，请检查其中的服务端凭据。')
}

function readPlatformPort() {
  const envFile = join(composeDir, '.env')
  const content = existsSync(envFile) ? readFileSync(envFile, 'utf8') : ''
  const match = content.match(/^\s*PLATFORM_API_PORT\s*=\s*(\d+)\s*$/m)
  return match ? Number(match[1]) : 8000
}

function startCompose() {
  console.log('[platform] 启动 PostgreSQL、Redis、Milvus、MinIO、推理服务、API 和 Worker...')
  const result = spawnSync('docker', ['compose', 'up', '-d'], {
    cwd: composeDir,
    stdio: 'inherit'
  })
  if (result.status !== 0) {
    throw new Error('docker compose up -d 执行失败，请检查上方日志。')
  }
}

async function waitForApi(port) {
  const url = `http://127.0.0.1:${port}/v1/ready`
  console.log('[platform] 等待平台 API 就绪...')
  for (let attempt = 0; attempt < 90; attempt += 1) {
    try {
      const response = await fetch(url)
      if (response.ok) {
        const payload = await response.json()
        const checks = payload.checks || {}
        if (payload.status === 'ok' && Object.values(checks).every(Boolean)) {
          console.log('[platform] 平台 API 已就绪。')
          return
        }
      }
    } catch {
      // API 容器可能仍在启动，继续等待。
    }
    await sleep(2000)
  }
  throw new Error(`平台 API 未能在规定时间内就绪：${url}`)
}

function ensureAttu() {
  console.log('[platform] 启动 Attu 图形界面服务...')
  const result = spawnSync(
    'docker',
    ['compose', '--profile', 'data', '--profile', 'tools', 'up', '-d', 'attu'],
    { cwd: composeDir, stdio: 'inherit' }
  )
  if (result.status !== 0) {
    console.warn('[platform] Attu 启动失败，但不影响知识库服务使用。')
    return
  }
  console.log('[platform] Attu 已运行：http://127.0.0.1:7000')
}

function startElectron() {
  console.log('[platform] 启动 Electron 开发客户端...')
  const child = spawn('npm', ['run', 'dev'], {
    cwd: root,
    stdio: 'inherit',
    shell: process.platform === 'win32'
  })
  child.on('exit', (code) => process.exit(code ?? 0))
}

async function main() {
  await ensureDocker()
  ensureComposeEnv()
  startCompose()
  const port = readPlatformPort()
  await waitForApi(port)
  ensureAttu()
  console.log(`[platform] 服务端文档：http://127.0.0.1:${port}/docs`)
  console.log('[platform] Attu 图形界面：http://127.0.0.1:7000')
  if (withApp) startElectron()
}

main().catch((error) => {
  console.error(`[platform] ${error.message}`)
  process.exit(1)
})
