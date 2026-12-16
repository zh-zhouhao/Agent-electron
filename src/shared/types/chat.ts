/** 每轮聊天结束时返回的完整结果，供页面校准已经收到的流式内容。 */
export interface ChatReply {
  reply: string
  /** 检索、技能激活、工具调用等实际发生的步骤。 */
  steps: string[]
  /** 主动停止时保留页面上的部分文本，本轮问答不写入历史。 */
  cancelled?: boolean
}
