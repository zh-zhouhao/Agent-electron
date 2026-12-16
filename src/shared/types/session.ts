/** 只跨轮保存用户问题和最终回复，工具调用过程留在当前轮。 */
export interface ChatHistoryItem {
  role: 'user' | 'assistant'
  content: string
}

/** 列表只加载摘要，选中会话后再读取具体消息。 */
export interface ChatSessionMeta {
  id: string
  title: string
  /** user 和 assistant 各算一条消息。 */
  messageCount: number
}
