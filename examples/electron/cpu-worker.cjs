/* eslint-disable @typescript-eslint/no-require-imports */
const { parentPort } = require('node:worker_threads')
const { fibonacci } = require('./fibonacci.cjs')

/**
 * Node.js Worker 的入口。主进程通过 run-heavy-worker 接口创建该线程，
 * 用独立线程运行耗时的斐波那契计算，主进程仍可处理窗口和 IPC 事件。
 */
// 每个 Worker 只处理一次请求，移除监听器后线程会在任务完成时自动退出。
parentPort.once('message', (n) => {
  // 1. 从主线程收到计算参数 n，记录计算开始时间。
  const start = Date.now()
  // 2. 在当前线程计算斐波那契值，统计本次计算耗时。
  const value = fibonacci(n)
  const elapsedMs = Date.now() - start
  // 3. 将结果和耗时回传给主线程，由 IPC 处理器返回给渲染进程。
  parentPort.postMessage({ value, elapsedMs })
})
