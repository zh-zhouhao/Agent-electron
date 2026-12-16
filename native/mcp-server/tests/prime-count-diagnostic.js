// 查看素数统计工具的原始文本，以及「耗时毫秒」附近的字符编码。
const assert = require('node:assert/strict')
const { callTool, runRequests } = require('./stdio-client')

const [response] = runRequests([callTool(1, 'prime-count', { n: 1000 })])
assert.equal(response.result.isError, false)
const text = response.result.content[0].text
assert.equal(JSON.parse(text).素数个数, 168)

const index = text.indexOf('耗时毫秒')
assert.ok(index >= 0)
const excerpt = text.slice(Math.max(0, index - 6), index + 6)
console.log('=== text 字段原始值 ===')
console.log(JSON.stringify(text))
console.log('=== 「耗时毫秒」附近的字符与码点 ===')
for (const character of excerpt) {
  console.log(
    'U+' + character.codePointAt(0).toString(16).padStart(4, '0'),
    JSON.stringify(character)
  )
}
