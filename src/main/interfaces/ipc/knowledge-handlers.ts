import { BrowserWindow, dialog, ipcMain, type OpenDialogOptions } from 'electron'
import { open } from 'node:fs/promises'
import { basename, extname } from 'node:path'
import type { KnowledgeSnapshot } from '../../../shared/types'
import { agentProcess } from '../../infrastructure/agent/agent-process'

const MAX_BYTES = 2 * 1024 * 1024

/** 使用原生选择框授权一次文件读取。页面只接收摘要，无法传入任意本地路径。 */
export function registerKnowledgeHandlers(): void {
  ipcMain.handle('knowledge-list', () => agentProcess.request<KnowledgeSnapshot>('knowledge.list'))
  ipcMain.handle('knowledge-delete', (_event, id: string) => {
    if (typeof id !== 'string' || !/^[a-zA-Z0-9_-]{1,128}$/.test(id))
      throw new Error('无效的文档编号')
    return agentProcess.request<KnowledgeSnapshot>('knowledge.delete', { id })
  })

  ipcMain.handle('knowledge-import', async (event): Promise<KnowledgeSnapshot | null> => {
    // 1. 拥有者是发起操作的窗口。取消选择时不启动 Python 或发出网络请求。
    const owner = BrowserWindow.fromWebContents(event.sender)
    const options: OpenDialogOptions = {
      title: '上传 Markdown 到知识库',
      properties: ['openFile'],
      filters: [{ name: 'Markdown', extensions: ['md', 'markdown'] }]
    }
    const selection = owner
      ? await dialog.showOpenDialog(owner, options)
      : await dialog.showOpenDialog(options)
    if (selection.canceled || !selection.filePaths[0]) return null

    // 2. 主进程校验扩展名、大小与编码。仅文件名和文本可进入后续处理。
    const path = selection.filePaths[0]
    const text = await readMarkdown(path)
    return agentProcess.request<KnowledgeSnapshot>('knowledge.import', {
      name: basename(path),
      text
    })
  })
}

/** 限制实际读取的字节数，避免文件在选中后持续增长。 */
async function readMarkdown(path: string): Promise<string> {
  if (!['.md', '.markdown'].includes(extname(path).toLowerCase()))
    throw new Error('请选择 Markdown 文件')
  const file = await open(path, 'r')
  try {
    const stat = await file.stat()
    if (!stat.isFile() || stat.size > MAX_BYTES) throw new Error('请选择不超过 2 MiB 的普通文件')
    const bytes = Buffer.alloc(stat.size)
    let offset = 0
    while (offset < stat.size) {
      const { bytesRead } = await file.read(bytes, offset, stat.size - offset, offset)
      if (!bytesRead) throw new Error('文件已更改，请重新选择')
      offset += bytesRead
    }
    try {
      return new TextDecoder('utf-8', { fatal: true }).decode(bytes)
    } catch {
      throw new Error('请先把文档保存为 UTF-8 编码')
    }
  } finally {
    await file.close()
  }
}
