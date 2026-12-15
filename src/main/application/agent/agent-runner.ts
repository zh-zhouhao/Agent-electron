/**
 * Agent 应用服务的稳定入口。
 *
 * 1. 对外暴露固定的 runAgent API，IPC 和联调脚本不依赖工作流内部文件名。
 * 2. 实际的多轮工具调用编排位于 workflows/agent-workflow.ts。
 * 3. 后续增加规划、审批或人工介入步骤时，只需扩展工作流实现。
 */
export { runAgent, type AgentResult, type AgentMetrics } from '../workflows/agent-workflow'
