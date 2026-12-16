/** 页面只接收文档摘要，正文、本机路径和向量均不通过此接口返回。 */
export interface KnowledgeDocument {
  id: string
  name: string
  chunks: number
  /** ISO 8601 时间，由渲染进程转换为用户当地时间。 */
  updatedAt: string
}

/** 列表、导入和删除均返回操作后的快照，界面据此更新存储位置与文档列表。 */
export interface KnowledgeSnapshot {
  mode: 'local' | 'remote'
  documents: KnowledgeDocument[]
}
