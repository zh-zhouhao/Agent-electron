// 主进程和 worker 线程共享的纯函数
// 纯函数：不依赖环境（Node/浏览器），可被任意进程安全引用

// 递归斐波那契，故意写成低效实现，用来制造 CPU 密集计算
export function fibonacci(n: number): number {
  if (n <= 1) return n
  return fibonacci(n - 1) + fibonacci(n - 2)
}

// 计算量：n=43 大约需要 2~3 秒，足以演示阻塞效果
export const HEAVY_N = 43
