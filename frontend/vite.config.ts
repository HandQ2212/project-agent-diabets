import { defineConfig } from 'vite';
// Hai trang từ một bộ mã. SITE chọn trang được dựng: `user` (index.html) hoặc `admin` (admin.html); mỗi bản dựng chỉ chứa mã của trang đó.
// Lúc phát triển, một máy chủ phục vụ cả hai: / và /admin.html. API_URL: API ở cổng khác.
const site = process.env.SITE ?? 'user';
if (!['user', 'admin'].includes(site)) throw new Error(`SITE phải là user hoặc admin, không phải ${site}`);
export default defineConfig({
  build: { rollupOptions: { input: site === 'admin' ? 'admin.html' : 'index.html' } },
  server: { proxy: { '/api': process.env.API_URL ?? 'http://localhost:8000' } }
});
