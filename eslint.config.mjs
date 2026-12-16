import { defineConfig } from 'eslint/config'
import tseslint from '@electron-toolkit/eslint-config-ts'
import eslintConfigPrettier from '@electron-toolkit/eslint-config-prettier'

export default defineConfig(
  {
    // 1. Electron 运行时代码继续由 ESLint 检查，尽早发现跨进程接口问题。
    // 2. C++ 子工程中的 Node.js 验证脚本由它自己的构建入口维护，不混入主工程规则。
    // 3. 构建产物和依赖目录不参与检查，避免把生成文件当成业务源码。
    ignores: ['**/node_modules', '**/dist', '**/out', 'native/**', '.packaging/**', 'python/**']
  },
  tseslint.configs.recommended,
  eslintConfigPrettier
)
