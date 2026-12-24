/**
 * @file vite.config.ts
 * @description Configuração do Vite para desenvolvimento local, proxy de API, aliases e divisão de chunks em build de produção.
 */
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

// Referência oficial: https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  resolve: {
    // Alias "@" aponta para a pasta src para importações absolutas
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 5173,
    host: '0.0.0.0',
    // Proxy redireciona chamadas /api para o backend FastAPI local evitando problemas de CORS
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    rollupOptions: {
      output: {
        // Separa bibliotecas pesadas em chunks dedicados para otimizar cache e carregamento inicial
        manualChunks: {
          'vendor-react': ['react', 'react-dom', 'react-router-dom', '@tanstack/react-query'],
          'vendor-echarts': ['echarts'],
          'vendor-icons': ['lucide-react'],
        },
      },
    },
    chunkSizeWarningLimit: 600,
  },
});
