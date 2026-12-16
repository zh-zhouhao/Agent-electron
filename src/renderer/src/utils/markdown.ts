/** 模型回复可能包含来自文档或工具的 HTML，所有文本在拼接标签前统一转义。 */
function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function renderInline(text: string): string {
  return escapeHtml(text)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>')
}

/** 逐行解析标题、列表、引用和段落。离开列表时要补齐闭合标签。 */
function renderBlock(text: string): string {
  const lines = text.split('\n')
  let html = ''
  let listOpen = false
  for (const line of lines) {
    const heading = line.match(/^(#{1,4})\s+(.*)$/)
    if (heading) {
      if (listOpen) {
        html += '</ul>'
        listOpen = false
      }
      const level = heading[1].length
      html += `<h${level}>${renderInline(heading[2])}</h${level}>`
      continue
    }
    const listItem = line.match(/^\s*[-*]\s+(.*)$/)
    if (listItem) {
      if (!listOpen) {
        html += '<ul>'
        listOpen = true
      }
      html += `<li>${renderInline(listItem[1])}</li>`
      continue
    }
    const quote = line.match(/^\s*>\s?(.*)$/)
    if (quote) {
      if (listOpen) {
        html += '</ul>'
        listOpen = false
      }
      html += `<blockquote>${renderInline(quote[1])}</blockquote>`
      continue
    }
    if (listOpen) {
      html += '</ul>'
      listOpen = false
    }
    if (line.trim() === '') continue
    html += `<p>${renderInline(line)}</p>`
  }
  if (listOpen) html += '</ul>'
  return html
}

/** 将常用 Markdown 语法转换为页面可显示的 HTML，供流式终态和历史记录共用。 */
export function renderMarkdown(text: string): string {
  // 1. 按代码围栏切分，奇数位置为代码块，偶数位置为普通段落。
  const parts = text.split(/```/g)
  let html = ''
  for (let i = 0; i < parts.length; i++) {
    if (i % 2 === 1) {
      // 2. 代码块去掉首行语言标签，保留代码中的 Markdown 字符。
      const newline = parts[i].indexOf('\n')
      const code = newline >= 0 ? parts[i].slice(newline + 1) : parts[i]
      html += `<pre><code>${escapeHtml(code.replace(/\n$/, ''))}</code></pre>`
    } else {
      // 3. 普通段落先识别块级结构，再处理行内样式。
      html += renderBlock(parts[i])
    }
  }
  return html
}
