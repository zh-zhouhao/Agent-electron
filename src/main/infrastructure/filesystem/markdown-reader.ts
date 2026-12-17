import { open } from 'node:fs/promises'
import { basename, extname } from 'node:path'
import type {
  KnowledgeUploadDocument,
  MarkdownDocument
} from '../../application/knowledge/knowledge-service'

const MAX_MARKDOWN_BYTES = 2 * 1024 * 1024
const MAX_PDF_BYTES = 12 * 1024 * 1024

async function readLimitedBytes(path: string, maxBytes: number): Promise<Buffer> {
  const file = await open(path, 'r')
  try {
    const stat = await file.stat()
    if (!stat.isFile() || stat.size > maxBytes) {
      throw new Error(`请选择不超过 ${Math.round(maxBytes / (1024 * 1024))} MiB 的普通文件`)
    }
    const bytes = Buffer.alloc(stat.size)
    let offset = 0
    while (offset < stat.size) {
      const { bytesRead } = await file.read(bytes, offset, stat.size - offset, offset)
      if (!bytesRead) throw new Error('文件已更改，请重新选择')
      offset += bytesRead
    }
    return bytes
  } finally {
    await file.close()
  }
}

/** 从主进程的原生选择框取得路径，限定读取量，兼容带 BOM 的 UTF-8 文件。 */
export async function readMarkdown(path: string): Promise<MarkdownDocument> {
  // 1. 文件选择器的筛选条件只影响显示，读取前仍要核对扩展名。
  if (!['.md', '.markdown'].includes(extname(path).toLowerCase())) {
    throw new Error('请选择 Markdown 文件')
  }
  // 2. 使用已打开的文件句柄检查大小，只读取检查时的字节数。
  const bytes = await readLimitedBytes(path, MAX_MARKDOWN_BYTES)
  // 3. 严格解码，遇到无效字节直接提示用户，避免向量库写入乱码。
  try {
    const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
    return { name: basename(path), text }
  } catch {
    throw new Error('请先把文档保存为 UTF-8 编码')
  }
}

/** 支持 Markdown 与 PDF。二进制 PDF 使用 base64 通过 IPC 发送到本地 Agent。 */
export async function readKnowledgeFile(path: string): Promise<KnowledgeUploadDocument> {
  const extension = extname(path).toLowerCase()
  if (extension === '.md' || extension === '.markdown') return readMarkdown(path)
  if (extension !== '.pdf') throw new Error('请选择 Markdown 或 PDF 文件')
  const bytes = await readLimitedBytes(path, MAX_PDF_BYTES)
  if (bytes.length < 5 || bytes.subarray(0, 5).toString('latin1') !== '%PDF-') {
    throw new Error('文件不是有效的 PDF 文档')
  }
  return {
    name: basename(path),
    contentType: 'application/pdf',
    contentBase64: bytes.toString('base64')
  }
}
