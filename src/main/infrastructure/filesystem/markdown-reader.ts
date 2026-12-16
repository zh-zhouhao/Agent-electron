import { open } from 'node:fs/promises'
import { basename, extname } from 'node:path'
import type { MarkdownDocument } from '../../application/knowledge/knowledge-service'

const MAX_BYTES = 2 * 1024 * 1024

/** 从主进程的原生选择框取得路径，限定读取量，兼容带 BOM 的 UTF-8 文件。 */
export async function readMarkdown(path: string): Promise<MarkdownDocument> {
  // 1. 文件选择器的筛选条件只影响显示，读取前仍要核对扩展名。
  if (!['.md', '.markdown'].includes(extname(path).toLowerCase())) {
    throw new Error('请选择 Markdown 文件')
  }
  const file = await open(path, 'r')
  try {
    // 2. 使用已打开的文件句柄检查大小，只读取检查时的字节数。
    const stat = await file.stat()
    if (!stat.isFile() || stat.size > MAX_BYTES) throw new Error('请选择不超过 2 MiB 的普通文件')
    const bytes = Buffer.alloc(stat.size)
    let offset = 0
    while (offset < stat.size) {
      const { bytesRead } = await file.read(bytes, offset, stat.size - offset, offset)
      if (!bytesRead) throw new Error('文件已更改，请重新选择')
      offset += bytesRead
    }
    // 3. 严格解码，遇到无效字节直接提示用户，避免向量库写入乱码。
    try {
      const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
      return { name: basename(path), text }
    } catch {
      throw new Error('请先把文档保存为 UTF-8 编码')
    }
  } finally {
    await file.close()
  }
}
