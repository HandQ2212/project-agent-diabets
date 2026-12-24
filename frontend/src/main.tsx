/** Trang người dùng: Trang chủ và Hỏi đáp. Phần kỹ thuật và quản lý nằm ở trang riêng (src/admin). */
import React, { useEffect } from 'react';
import { createRoot } from 'react-dom/client';
import './fonts.ts';
import './style.css';
import { APP_NAME, TAGLINE } from './brand.ts';
import { Chat } from './Chat';
import { Home } from './Home';
import { Mark } from './AgentList';
import { healthLabel, useHashView, useHealth } from './site.ts';
import { useChat } from './useChat.ts';

const PATHS = { home: '', chat: 'hoi-dap' } as const;

function App() {
  const [view, go] = useHashView(PATHS, 'home');
  const health = useHealth();
  const label = healthLabel(health);
  const ollamaDown = health?.services?.ollama === false;
  const chat = useChat(ollamaDown);

  useEffect(() => {
    document.title = view === 'home' ? `${APP_NAME} – ${TAGLINE}` : `Hỏi đáp – ${APP_NAME}`;
    window.scrollTo(0, 0);
  }, [view]);

  return (
    <div className={`site site-${view}`}>
      <a className="skip-link" href="#main">Đến nội dung chính</a>
      <header className="site-bar">
        <a className="brand" href="#/"><Mark size={34} /><span>{APP_NAME}</span></a>
        <nav aria-label="Điều hướng chính">
          <a href="#/" aria-current={view === 'home' ? 'page' : undefined}>Trang chủ</a>
          <a href="#/hoi-dap" aria-current={view === 'chat' ? 'page' : undefined}>
            Hỏi đáp{chat.busy && view !== 'chat' && <i className="nav-busy" aria-label="đang trả lời" />}
          </a>
        </nav>
      </header>
      {label.state === 'offline' && <p className="site-down" role="status">Hệ thống đang tạm nghỉ, bạn quay lại sau ít phút nhé. Cần gấp thì gọi 115.</p>}
      <main id="main" tabIndex={-1}>
        {view === 'home' && <Home chat={chat} ollamaDown={ollamaDown} onAsk={() => go('chat')} />}
        {view === 'chat' && <Chat chat={chat} ollamaDown={ollamaDown} />}
        {view === 'home' && (
          <footer>
            <strong>{APP_NAME}</strong>
            <p>Đồ án học thuật. Thông tin để tham khảo, không thay thế tư vấn của bác sĩ. Có dấu hiệu cấp cứu, hãy gọi 115.</p>
          </footer>
        )}
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(<App />);
