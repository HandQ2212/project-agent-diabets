import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import type { HealthStatus } from './types';
import { Chat } from './pages/Chat';
import { About } from './pages/About';
import { Placeholder } from './pages/Placeholder';

const ROUTES = [
  { id: 'chat', label: 'Trò chuyện' },
  { id: 'profile', label: 'Hồ sơ' },
  { id: 'tracking', label: 'Theo dõi' },
  { id: 'about', label: 'Giới thiệu' },
] as const;
type RouteId = (typeof ROUTES)[number]['id'];

const routeFromHash = (): RouteId => {
  const id = location.hash.replace('#/', '');
  return (ROUTES.find(r => r.id === id)?.id ?? 'chat');
};

function useHealth() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    fetch('/api/health')
      .then(r => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(h => { setHealth(h); setOffline(false); })
      .catch(() => setOffline(true));
  }, []);
  return { health, offline };
}

function App() {
  const [route, setRoute] = useState<RouteId>(routeFromHash);
  const { health, offline } = useHealth();

  useEffect(() => {
    const onHash = () => setRoute(routeFromHash());
    addEventListener('hashchange', onHash);
    return () => removeEventListener('hashchange', onHash);
  }, []);

  const status = offline ? ['offline', 'Mất kết nối máy chủ'] : !health ? ['loading', 'Đang kiểm tra…']
    : health.engine.ready ? ['online', 'Sẵn sàng'] : ['partial', 'AI chưa sẵn sàng'];

  return (
    <div className="shell">
      <a className="skip" href="#main">Bỏ qua điều hướng</a>
      <header className="topbar">
        <a className="brand" href="#/chat"><span className="logo" aria-hidden>◐</span>DCIS<small>Trợ lý đái tháo đường</small></a>
        <nav aria-label="Điều hướng chính">
          {ROUTES.map(r => (
            <a key={r.id} href={`#/${r.id}`} aria-current={route === r.id ? 'page' : undefined}>{r.label}</a>
          ))}
        </nav>
        <span className={`status ${status[0]}`} role="status">{status[1]}</span>
      </header>
      <main id="main" tabIndex={-1}>
        {route === 'chat' && <Chat />}
        {route === 'profile' && (
          <Placeholder phase="Giai đoạn 2 — Patient Memory" title="Hồ sơ sức khỏe"
            intro="Thông tin được lưu chỉ khi bạn đồng ý, kèm nguồn gốc và mức độ xác minh."
            items={['Hồ sơ nền: tuổi, loại đái tháo đường đã xác nhận, bệnh đi kèm, thai kỳ',
              'Thuốc đang dùng và phản ứng bất lợi đã ghi nhận',
              'Xét nghiệm: HbA1c, glucose đói, OGTT, chức năng thận, albumin niệu',
              'Phân biệt dữ kiện đã xác minh, lời kể và giả thuyết của AI',
              'Quản lý đồng ý lưu trữ, xuất và xóa dữ liệu']} />
        )}
        {route === 'tracking' && (
          <Placeholder phase="Giai đoạn 2 — Longitudinal Analysis" title="Theo dõi đường huyết"
            intro="Nhận ra xu hướng theo ngày, tuần, tháng thay vì đánh giá từng chỉ số riêng lẻ."
            items={['Nhập đường huyết thủ công kèm đơn vị và thời điểm đo',
              'Biểu đồ xu hướng, thời gian trong khoảng mục tiêu (TIR)',
              'Phát hiện hạ/tăng đường huyết lặp lại và mẫu bất thường (ML)',
              'Dự báo đường huyết 30–60 phút khi có dữ liệu CGM (DL)',
              'Diễn biến HbA1c theo thời gian',
              'Phân biệt dữ liệu máy đo/CGM với xét nghiệm phòng thí nghiệm']} />
        )}
        {route === 'about' && <About health={health} />}
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
