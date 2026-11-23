import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import type { HealthStatus } from './types';
import { Chat } from './pages/Chat';
import { About } from './pages/About';
import { Profile } from './pages/Profile';
import { Tracking } from './pages/Tracking';
import { RiskAssessment } from './pages/RiskAssessment';

const ROUTES = [
  { id: 'chat', label: 'Trò chuyện' },
  { id: 'risk', label: 'Đánh giá nguy cơ' },
  { id: 'tracking', label: 'Theo dõi' },
  { id: 'profile', label: 'Hồ sơ' },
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
        {route === 'risk' && <RiskAssessment />}
        {route === 'profile' && <Profile />}
        {route === 'tracking' && <Tracking />}
        {route === 'about' && <About health={health} />}
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
