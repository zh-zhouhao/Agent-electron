// 1. 读取系统信息。整个页面只依赖自己的 window.api。
const system = document.querySelector('#system')
window.api
  .getSystemInfo()
  .then((info) => {
    system.textContent = [
      info.platform + ' / ' + info.arch,
      info.cpuCores + ' 个逻辑核心',
      'Node ' + info.nodeVersion,
      'Electron ' + info.electronVersion
    ].join('  ·  ')
  })
  .catch((error) => {
    system.textContent = error.message
  })

// 2. 每收到主进程主动发来的消息就更新计数，页面离开时取消订阅。
let pushCount = 0
const unsubscribe = window.api.onPushMessage(({ time, count }) => {
  pushCount = count
  document.querySelector('#count').textContent = '第 ' + count + ' 条'
  document.querySelector('#clock').textContent = time
})
window.addEventListener('pagehide', () => unsubscribe(), { once: true })

// 3. 每次只运行一个实验，同时显示计算耗时和等待期间收到的消息数。
const buttons = document.querySelectorAll('button')
// eslint-disable-next-line @typescript-eslint/explicit-function-return-type
async function compare(target, calculate) {
  const output = document.querySelector(target)
  const before = pushCount
  for (const button of buttons) button.disabled = true
  output.textContent = '计算中…'
  try {
    const { value, elapsedMs } = await calculate()
    output.textContent = [
      value,
      elapsedMs + ' ms',
      '收到 ' + (pushCount - before) + ' 条推送'
    ].join('  ·  ')
  } catch (error) {
    output.textContent = error.message
  } finally {
    for (const button of buttons) button.disabled = false
  }
}
document.querySelector('#main').onclick = () => compare('#main-result', window.api.runHeavyOnMain)
document.querySelector('#worker').onclick = () =>
  compare('#worker-result', window.api.runHeavyOnWorker)
