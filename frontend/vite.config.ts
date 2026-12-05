import { defineVibeCodingConfig } from '@ottermind/vibecoding-tanstack-config'

export default defineVibeCodingConfig({
  extraConfig: {
    server: {
      port: 5173,
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8000',
          changeOrigin: true,
          // 后端路由本身带 /api 前缀，因此不重写（对齐 docs/前后端接口对齐标准.md §2.1）
        },
      },
    },
  },
})
