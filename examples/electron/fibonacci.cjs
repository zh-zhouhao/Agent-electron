/** 主进程与 Worker 使用相同的递归算法，便于观察耗时计算对界面响应的影响。 */
// eslint-disable-next-line @typescript-eslint/explicit-function-return-type
function fibonacci(n) {
  // 1. 输入为 0 或 1 时直接返回，终止递归。
  if (n <= 1) return n
  // 2. 保留重复计算，模拟 CPU 密集型任务。
  return fibonacci(n - 1) + fibonacci(n - 2)
}

// 两个 IPC 通道使用相同输入，避免比较时引入不同的计算量。
const HEAVY_N = 43

module.exports = { fibonacci, HEAVY_N }
