import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('./src/web', import.meta.url));
const outDir = fileURLToPath(new URL('./dist', import.meta.url));

export default defineConfig({
  root,
  plugins: [react()],
  build: { outDir, emptyOutDir: true },
  server: {
    port: 3000,
    strictPort: true,
    // Regex key so only "/api/..." is proxied (a plain '/api' would also catch /api.js)
    proxy: { '^/api/': 'http://localhost:8000' },
  },
});
