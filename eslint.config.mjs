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
  {
    // 应用层声明所需的能力，具体的文件读写、进程和窗口对象由启动模块接入。
    files: ['src/main/application/**/*.ts'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: [
                'electron',
                'node:*',
                '**/infrastructure/**',
                '**/interfaces/**',
                '**/bootstrap/**'
              ],
              message: '请在应用层定义所需接口，并在 bootstrap/create-services.ts 中传入实现。'
            }
          ]
        }
      ]
    }
  },
  {
    files: ['src/main/interfaces/ipc/**/*.ts'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['**/infrastructure/**', '**/bootstrap/**'],
              message: 'IPC 处理器通过应用服务执行业务，避免直接依赖持久化或子进程。'
            }
          ]
        }
      ]
    }
  },
  eslintConfigPrettier
)
