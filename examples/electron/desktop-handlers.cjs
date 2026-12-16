/* eslint-disable @typescript-eslint/no-require-imports, @typescript-eslint/explicit-function-return-type */
const { ipcMain } = require('electron')
const os = require('node:os')
const { join } = require('node:path')
const { Worker } = require('node:worker_threads')
const { fibonacci, HEAVY_N } = require('./fibonacci.cjs')

function registerDesktopHandlers() {
  // 1. 从主进程获取系统和运行时信息，页面无需直接访问 Node 模块。
  ipcMain.handle('get-system-info', () => ({
    platform: process.platform,
    arch: process.arch,
    nodeVersion: process.versions.node ?? '',
    electronVersion: process.versions.electron ?? '',
    cpuCores: os.cpus().length
  }))
  // 2. 直接在主进程计算。计算期间主进程无法执行下面的定时推送。
  ipcMain.handle('run-heavy-main', () => {
    const start = Date.now()
    const value = fibonacci(HEAVY_N)
    return { value, computedBy: 'main-process', elapsedMs: Date.now() - start }
  })

  // 3. 把相同的计算交给独立线程，主进程等待结果期间仍能发送推送。
  ipcMain.handle('run-heavy-worker', runInWorker)
}

function runInWorker() {
  return new Promise((resolve, reject) => {
    const worker = new Worker(join(__dirname, 'cpu-worker.cjs'))
    worker.once('message', (result) => {
      resolve({ ...result, computedBy: 'worker-thread' })
    })
    worker.once('error', reject)
    worker.postMessage(HEAVY_N)
  })
}

/** 每秒向当前窗口推送时间和推送次数，供渲染进程的 onPushMessage() 订阅。 */
function startPushLoop(window) {
  let pushCount = 0
  const timer = setInterval(() => {
    if (window.isDestroyed()) return
    const message = { time: new Date().toLocaleTimeString(), count: ++pushCount }
    window.webContents.send('push-message', message)
  }, 1000)
  return () => clearInterval(timer)
}

module.exports = { registerDesktopHandlers, startPushLoop }
