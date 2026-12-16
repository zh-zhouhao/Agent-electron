import { spawnSync } from 'node:child_process'
import { chmodSync, copyFileSync, existsSync, mkdirSync, rmSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const packagingRoot = resolve(projectRoot, '.packaging')
const stagingDir = resolve(packagingRoot, 'native')
// 1. 默认从 Electron 工程内部的 native 目录查找原生子工程。
// 2. 允许 MCP_CPP_PROJECT_DIR 覆盖默认位置，继续兼容外部构建机和 CI。
// 3. 其余构建与暂存流程保持不变，确保打包时仍然把 mcp-server 放入 resources/native。
const cppProjectDir = resolve(
  process.env.MCP_CPP_PROJECT_DIR || join(projectRoot, 'native', 'mcp-server')
)
const executableName = process.platform === 'win32' ? 'mcp-server.exe' : 'mcp-server'
const shouldBuild = process.argv.includes('--build') && !process.env.MCP_CPP_EXE

// eslint-disable-next-line @typescript-eslint/explicit-function-return-type
function run(command, args, cwd) {
  console.log(`[native] ${command} ${args.join(' ')}`)
  const result = spawnSync(command, args, { cwd, stdio: 'inherit', shell: false })
  if (result.error) throw result.error
  if (result.status !== 0) {
    throw new Error(`${command} 执行失败，退出码 ${result.status ?? 'unknown'}`)
  }
}

if (!process.env.MCP_CPP_EXE && !existsSync(cppProjectDir)) {
  throw new Error(
    `找不到 C++ 工程：${cppProjectDir}\n` +
      '请设置 MCP_CPP_PROJECT_DIR，或用 MCP_CPP_EXE 指向已编译的 mcp-server。'
  )
}

let defaultExecutable

if (process.platform === 'win32') {
  if (shouldBuild) {
    run('cmake', ['--preset', 'windows-vs2022'], cppProjectDir)
    run(
      'cmake',
      ['--build', '--preset', 'windows-release', '--target', 'mcp-server'],
      cppProjectDir
    )
  }
  defaultExecutable = join(cppProjectDir, 'build', 'exe', 'mcp-server', executableName)
} else {
  const nativeBuildDir = resolve(packagingRoot, 'cmake', `${process.platform}-${process.arch}`)
  if (shouldBuild) {
    run(
      'cmake',
      ['-S', cppProjectDir, '-B', nativeBuildDir, '-DCMAKE_BUILD_TYPE=Release'],
      projectRoot
    )
    run(
      'cmake',
      ['--build', nativeBuildDir, '--config', 'Release', '--target', 'mcp-server'],
      projectRoot
    )
  }
  defaultExecutable = join(nativeBuildDir, 'exe', 'mcp-server', executableName)
}

const sourceExecutable = resolve(process.env.MCP_CPP_EXE || defaultExecutable)

if (!existsSync(sourceExecutable) || !statSync(sourceExecutable).isFile()) {
  throw new Error(
    `找不到 C++ MCP Server：${sourceExecutable}\n` +
      '请先执行 npm run native:build，或设置 MCP_CPP_EXE 指向预编译文件。'
  )
}

const relativeStagingPath = relative(packagingRoot, stagingDir)
if (
  !relativeStagingPath ||
  relativeStagingPath.startsWith(`..${sep}`) ||
  relativeStagingPath === '..'
) {
  throw new Error(`拒绝清理非打包目录：${stagingDir}`)
}

rmSync(stagingDir, { recursive: true, force: true })
mkdirSync(stagingDir, { recursive: true })

const stagedExecutable = join(stagingDir, executableName)
copyFileSync(sourceExecutable, stagedExecutable)
if (process.platform !== 'win32') chmodSync(stagedExecutable, 0o755)

console.log(`[native] 已暂存：${sourceExecutable}`)
console.log(`[native]       → ${stagedExecutable}`)
