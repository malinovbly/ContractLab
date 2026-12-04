import { defineConfig } from 'vitest/config';
export default defineConfig({
  server: { host: '127.0.0.1', strictPort: true },
  build: { sourcemap: false },
  test: {
    environment: 'jsdom',
    setupFiles: ['./tests/setup.ts'],
    include: ['tests/**/*.test.tsx'],
  },
});
