import { BrowserWindow, dialog, type OpenDialogOptions } from 'electron'
import type { KnowledgeService } from '../../application/knowledge/knowledge-service'
import { handleRequest } from './handle-request'

/** 页面只能触发文件选择，不能把任意磁盘路径传给主进程。 */
export function registerKnowledgeHandlers(knowledge: KnowledgeService): void {
  handleRequest('listKnowledge', () => knowledge.list())
  handleRequest('deleteKnowledge', (_event, id) => knowledge.delete(id))

  handleRequest('importKnowledge', async (event) => {
    // 1. 在发起操作的窗口打开原生对话框，一次只选择一个 Markdown 或 PDF 文件。
    const owner = BrowserWindow.fromWebContents(event.sender)
    const options: OpenDialogOptions = {
      title: '上传文档到知识库',
      properties: ['openFile'],
      filters: [{ name: '知识库文档', extensions: ['md', 'markdown', 'pdf'] }]
    }
    const selection = owner
      ? await dialog.showOpenDialog(owner, options)
      : await dialog.showOpenDialog(options)

    // 2. 取消选择直接返回。只有用户选定文件后才进入读取和导入流程。
    const [path] = selection.filePaths
    if (selection.canceled || !path) return null
    return knowledge.importFile(path)
  })
}
