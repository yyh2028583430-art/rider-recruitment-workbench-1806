import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// 生产：Nginx（frontend 容器:80，宿主机 3000）把 /api/ 原样反代到 http://backend:8000
// 本地开发：Vite 把 /api 代理到 http://localhost:8000，前端代码统一使用相对路径 /api/v1/...
export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 1600,
  },
});
