import { existsSync, readdirSync, statSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const distDir = join(projectRoot, 'dist')
const requireInstaller = process.argv.includes('--installer')

// eslint-disable-next-line @typescript-eslint/explicit-function-return-type
function assertFile(path, label) {
  if (!existsSync(path) || !statSync(path).isFile() || statSync(path).size === 0) {
    throw new Error(`${label} 不存在或为空：${path}`)
  }
  console.log(`[verify] ${label}: ${path}`)
}

if (!existsSync(distDir)) throw new Error(`找不到打包输出目录：${distDir}`)

let assets
if (process.platform === 'win32') {
  const unpacked = join(distDir, 'win-unpacked')
  assets = join(unpacked, 'resources')
  assertFile(join(unpacked, 'electron-learning.exe'), '应用程序')
  assertFile(join(unpacked, 'resources', 'app.asar'), 'ASAR')
  assertFile(join(unpacked, 'resources', 'native', 'mcp-server.exe'), 'C++ MCP Server')
  assertFile(join(unpacked, 'resources', 'skills', 'loan-calculator.md'), 'Skill 资源')
} else if (process.platform === 'linux') {
  const unpacked = join(distDir, 'linux-unpacked')
  assets = join(unpacked, 'resources')
  assertFile(join(unpacked, 'electron-learning'), '应用程序')
  assertFile(join(unpacked, 'resources', 'app.asar'), 'ASAR')
  assertFile(join(unpacked, 'resources', 'native', 'mcp-server'), 'C++ MCP Server')
  assertFile(join(unpacked, 'resources', 'skills', 'loan-calculator.md'), 'Skill 资源')
} else if (process.platform === 'darwin') {
  const macDir = readdirSync(distDir, { withFileTypes: true }).find(
    (entry) => entry.isDirectory() && entry.name.startsWith('mac')
  )
  if (!macDir) throw new Error(`找不到 macOS 解包目录：${distDir}`)
  const resources = join(distDir, macDir.name, 'Electron Learning.app', 'Contents', 'Resources')
  assets = resources
  assertFile(join(resources, 'app.asar'), 'ASAR')
  assertFile(join(resources, 'native', 'mcp-server'), 'C++ MCP Server')
  assertFile(join(resources, 'skills', 'loan-calculator.md'), 'Skill 资源')
}

assertFile(join(assets, 'skills', 'meeting-summary.md'), '会议纪要 Skill')
assertFile(
  join(assets, 'agent', process.platform === 'win32' ? 'desktop-agent.exe' : 'desktop-agent'),
  'Python Agent'
)

// 直接运行发布目录内的解释器和原生扩展，避免只有文件存在但启动失败的安装包。
execFileSync(
  'uv',
  [
    'run',
    '--project',
    'python',
    '--no-sync',
    'python',
    '-m',
    'pytest',
    'python/tests/test_process.py',
    '-q'
  ],
  { cwd: projectRoot, stdio: 'inherit', env: { ...process.env, TEST_AGENT_RESOURCES: assets } }
)

if (requireInstaller) {
  const extensions =
    process.platform === 'win32'
      ? ['.exe']
      : process.platform === 'darwin'
        ? ['.dmg', '.zip']
        : ['.AppImage', '.deb']
  const artifacts = readdirSync(distDir).filter((name) =>
    extensions.some((extension) => name.endsWith(extension))
  )
  if (artifacts.length === 0) {
    throw new Error(`没有找到发行包（${extensions.join('、')}）：${distDir}`)
  }
  for (const artifact of artifacts) assertFile(join(distDir, artifact), '发行包')
}

console.log('[verify] 打包产物验证通过')
