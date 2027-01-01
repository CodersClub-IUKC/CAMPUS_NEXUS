/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

const django = 'http://127.0.0.1:8000';

// Django serves the page at /staff/ and finds the built files through the manifest.
export default defineConfig(({ command }) => ({
  base: command === 'build' ? '/static/staff/' : '/staff/',
  plugins: [react()],
  build: {
    outDir: '../campus_nexus/static/staff',
    emptyOutDir: true,
    // Not in a dot folder, because collectstatic skips those.
    manifest: 'manifest.json',
    chunkSizeWarningLimit: 900,
  },
  server: { proxy: { '/api': django, '/admin': django, '/static': django, '/media': django } },
  test: { environment: 'jsdom', setupFiles: './src/test/setup.ts' },
}));
