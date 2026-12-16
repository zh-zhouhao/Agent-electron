/* eslint-disable @typescript-eslint/no-require-imports, @typescript-eslint/explicit-function-return-type */
const assert = require('node:assert/strict')

// 1. 在隐藏窗口内通过真实的 Preload 依次调用三个请求，再接收一次定时推送。
async function exercise() {
  const info = await window.api.getSystemInfo()
  const main = await window.api.runHeavyOnMain()
  const worker = await window.api.runHeavyOnWorker()
  const push = await new Promise((resolve) => {
    const off = window.api.onPushMessage((data) => {
      off()
      resolve(data)
    })
  })
  return { info, main, worker, push }
}

// 2. 两条通道必须得到相同的第 43 个斐波那契数，并报告各自的执行位置。
async function verify(window) {
  const { info, main, worker, push } = await window.webContents.executeJavaScript(
    '(' + exercise.toString() + ')()'
  )
  assert.equal(info.platform, process.platform)
  assert.equal(info.arch, process.arch)
  assert.equal(info.nodeVersion, process.versions.node)
  assert.equal(info.electronVersion, process.versions.electron)
  assert.ok(info.cpuCores > 0)
  assert.equal(main.value, 433494437)
  assert.equal(worker.value, main.value)
  assert.equal(main.computedBy, 'main-process')
  assert.equal(worker.computedBy, 'worker-thread')
  assert.ok(main.elapsedMs > 0 && worker.elapsedMs > 0)
  assert.ok(push.count > 0 && push.time)
  console.log('[electron-example] 系统信息、主进程计算、Worker 计算和定时推送验证通过')
}

module.exports = { verify }
