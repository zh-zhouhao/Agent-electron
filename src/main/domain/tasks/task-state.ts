/**
 * 任务状态是应用层和界面层之间共享的最小状态模型。
 *
 * 1. queued 表示任务已经创建但尚未开始执行。
 * 2. running 表示任务正在调用模型、工具或其他外部资源。
 * 3. succeeded、failed、cancelled 分别描述三种结束结果。
 */
export type { TaskStatus, TaskSnapshot } from '../../../shared/types'
