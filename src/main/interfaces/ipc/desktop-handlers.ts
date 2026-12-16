import { ipcMain, type BrowserWindow } from 'electron'
import os from 'node:os'
import { join } from 'node:path'
import { Worker } from 'node:worker_threads'
import type { HeavyResult, PushMessage, SystemInfo } from '../../../shared/types'
import { fibonacci, HEAVY_N } from '../../infrastructure/workers/fibonacci'

/** 将主进程可读取的系统和运行时信息提供给 Preload 的 getSystemInfo()。 */
export function registerSystemHandlers(): void {
  ipcMain.handle('get-system-info', (): SystemInfo => ({
    platform: process.platform,
    arch: process.arch,
    nodeVersion: process.versions.node ?? '',
    electronVersion: process.versions.electron ?? '',
    cpuCores: os.cpus().length
  }))
}

/** 注册同一项计算的两种实现，用来比较主进程计算与 Worker 线程计算。 */
export function registerWorkerHandlers(): void {
  // 直接在主进程计算。计算期间会占用主进程的事件循环。
  ipcMain.handle('run-heavy-main', (): HeavyResult => {
    const start = Date.now()
    const value = fibonacci(HEAVY_N)
    return { value, computedBy: 'main-process', elapsedMs: Date.now() - start }
  })

  ipcMain.handle('run-heavy-worker', (): Promise<HeavyResult> => {
    return new Promise((resolve, reject) => {
      // 1. 启动构建产物 worker.js，把计算输入发给独立线程。
      const worker = new Worker(join(__dirname, 'worker.js'))
      worker.postMessage(HEAVY_N)

      // 2. 收到计算结果后完成 IPC 请求，并结束本次使用的 Worker。
      worker.once('message', (result: { value: number; elapsedMs: number }) => {
        resolve({ ...result, computedBy: 'worker-thread' })
        void worker.terminate()
      })
      // 3. Worker 抛出错误时，通过 Promise 将失败传回调用方。
      worker.once('error', reject)
    })
  })
}

/** 每秒向当前窗口推送时间和推送次数，供渲染进程的 onPushMessage() 订阅。 */
export function startPushLoop(getWindow: () => BrowserWindow | null): void {
  let pushCount = 0
  setInterval(() => {
    // 1. 每次定时触发都重新获取窗口，窗口未创建或已销毁时跳过。
    const window = getWindow()
    if (!window || window.isDestroyed()) return

    // 2. 只有实际发送时才累加次数，并通过 push-message 通道发送到页面。
    const message: PushMessage = { time: new Date().toLocaleTimeString(), count: ++pushCount }
    window.webContents.send('push-message', message)
  }, 1000)
}
