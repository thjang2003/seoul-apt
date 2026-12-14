import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// base './': claude.ai 아티팩트처럼 하위 경로에 올려도 assets와 data/*.json을 상대 경로로 찾게 한다.
export default defineConfig({
  base: './',
  plugins: [react()],
  build: { outDir: 'dist', assetsDir: 'assets', sourcemap: false },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
});
