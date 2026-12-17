import type { KnowledgeSnapshot } from '../../../shared/types/knowledge'

/** 只把文件名和正文交给 Agent，本机绝对路径留在桌面端。 */
export interface MarkdownDocument {
  name: string
  text: string
}

/** Markdown 使用 text，PDF 等二进制文件使用 contentBase64。 */
export interface KnowledgeUploadDocument {
  name: string
  text?: string
  contentBase64?: string
  contentType?: string
}

export interface KnowledgeAgent {
  listKnowledge(): Promise<KnowledgeSnapshot>
  importKnowledge(document: KnowledgeUploadDocument): Promise<KnowledgeSnapshot>
  deleteKnowledge(id: string): Promise<KnowledgeSnapshot>
}

type ReadKnowledgeDocument = (path: string) => Promise<KnowledgeUploadDocument>

/** 串联文档读取与知识库操作。Python 根据配置选择本机或企业知识库。 */
export class KnowledgeService {
  constructor(
    private readonly agent: KnowledgeAgent,
    private readonly readDocument: ReadKnowledgeDocument
  ) {}

  list(): Promise<KnowledgeSnapshot> {
    return this.agent.listKnowledge()
  }

  async importFile(path: string): Promise<KnowledgeSnapshot> {
    // 1. 读取用户选定的 Markdown。格式、大小或编码不合法时在本机终止。
    const document = await this.readDocument(path)
    // 2. 用 Agent 返回的最新快照刷新界面，无需在桌面端推断去重结果。
    return this.agent.importKnowledge(document)
  }

  delete(id: string): Promise<KnowledgeSnapshot> {
    // 保留远程知识库支持的编号范围，避免空值或路径被当作文档 ID。
    if (typeof id !== 'string' || !/^[a-zA-Z0-9_-]{1,128}$/.test(id)) {
      throw new Error('无效的文档编号')
    }
    return this.agent.deleteKnowledge(id)
  }
}
