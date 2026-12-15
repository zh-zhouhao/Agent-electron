/** Hub 的并发信号量。记录可用槽，并按加入顺序唤醒等待方。 */
export class Semaphore {
  private count: number
  private waiters: Array<() => void> = []

  constructor(count: number) {
    this.count = count
  }

  /** 占用一个槽。槽用完时，等待 release() 转交。 */
  acquire(): Promise<void> {
    if (this.count > 0) {
      this.count--
      return Promise.resolve()
    }
    return new Promise<void>((resolve) => this.waiters.push(resolve))
  }

  /** 优先把槽交给下一位等待方，队列为空时增加可用槽数。 */
  release(): void {
    const next = this.waiters.shift()
    if (next) next()
    else this.count++
  }
}

/** 按时间补充令牌，用于限制同一个工具的调用速率。 */
export class TokenBucket {
  private tokens: number
  private lastRefill = Date.now()

  constructor(
    private capacity: number,
    private refillPerSec: number
  ) {
    this.tokens = capacity
  }

  /** 根据经过的时间补充令牌，令牌数最多为设定的桶容量。 */
  private refill(): void {
    const now = Date.now()
    const elapsedSec = (now - this.lastRefill) / 1000
    this.tokens = Math.min(this.capacity, this.tokens + elapsedSec * this.refillPerSec)
    this.lastRefill = now
  }

  /** 先补充令牌，再尝试消耗一枚。返回 false 时由上层决定何时重试。 */
  tryAcquire(): boolean {
    this.refill()
    if (this.tokens >= 1) {
      this.tokens -= 1
      return true
    }
    return false
  }
}

/** 为 Hub 的所有调用限制总并发，并对指定工具限制每秒调用速率。 */
export class ToolLimiter {
  private semaphore: Semaphore
  private buckets = new Map<string, TokenBucket>()

  constructor(maxConcurrent = 4) {
    this.semaphore = new Semaphore(maxConcurrent)
  }

  /** 为指定工具配置令牌补充速率，桶容量按同一数值设置，可短时消耗积存令牌。 */
  limitTool(name: string, qps: number): void {
    this.buckets.set(name, new TokenBucket(qps, qps))
  }

  /** 申请执行许可，返回一个在调用结束后归还并发槽的函数。 */
  async acquire(name: string): Promise<() => void> {
    // 1. 先占用全局并发槽。
    await this.semaphore.acquire()

    // 2. 工具已配置限速时，每 100ms 尝试取得一次令牌。
    const bucket = this.buckets.get(name)
    if (bucket) {
      while (!bucket.tryAcquire()) {
        await new Promise((r) => setTimeout(r, 100))
      }
    }

    // 3. 调用方在 finally 中执行此函数，成功或失败都可归还槽位。
    return () => this.semaphore.release()
  }
}
