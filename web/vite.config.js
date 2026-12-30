import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const rootDir = fileURLToPath(new URL('.', import.meta.url))

// base: './' 让打包产物可以通过 file:// 直接加载（pywebview 加载 index.html）
// 多入口：index.html = 主界面（激活后才加载）；activation.html = 独立激活页（未激活时唯一加载的页面）
export default defineConfig({
  plugins: [vue()],
  base: './',
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 2000,
    rollupOptions: {
      input: {
        main: resolve(rootDir, 'index.html'),
        activation: resolve(rootDir, 'activation.html')
      }
    }
  },
  server: {
    port: 5173,
    strictPort: true
  }
})