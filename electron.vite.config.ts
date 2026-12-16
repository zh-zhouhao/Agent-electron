import { defineConfig, externalizeDepsPlugin } from 'electron-vite'

export default defineConfig({
  main: {
    plugins: [externalizeDepsPlugin()]
  },
  preload: {},
  renderer: {
    server: {
      host: '127.0.0.1',
      port: 3100,
      strictPort: true
    }
  }
})
