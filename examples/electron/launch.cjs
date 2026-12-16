/* eslint-disable @typescript-eslint/no-require-imports */
// 从普通 Node 进程启动示例。部分终端会让 Electron 跳过桌面模式，仅对子进程清除该设置。
const { spawnSync } = require('node:child_process')
const { join } = require('node:path')
const electron = require('electron')

const env = { ...process.env }
delete env.ELECTRON_RUN_AS_NODE
const smoke = process.argv.includes('--smoke')
const args = [join(__dirname, 'main.cjs')]
if (smoke) args.push('--smoke')

const result = spawnSync(electron, args, {
  env,
  windowsHide: true,
  stdio: 'inherit',
  timeout: smoke ? 90_000 : 0
})
if (result.error) throw result.error
process.exitCode = result.status ?? 1
