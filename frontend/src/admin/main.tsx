/** Trang quản lý: thêm tri thức, sửa đồ thị, thử tìm, thống kê và các trang kỹ thuật. Cần mật khẩu. */
import React, { useCallback, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import '../fonts.ts';
import '../style.css';
import './admin.css';
import { APP_NAME } from '../brand.ts';
import { Architecture } from '../Architecture';
import { Chat } from '../Chat';
import { DataModels } from '../DataModels';
import { Mark } from '../AgentList';
import { Icon, type IconName } from '../Icon';
import { Learn } from '../Learn';
import { Risk, type Kind } from '../Risk';
import { healthLabel, useHashView, useHealth } from '../site.ts';
import { useChat } from '../useChat.ts';
import { call, SIGNED_OUT } from './api.ts';
import { GraphPage } from './GraphPage';
import { KnowledgePage } from './KnowledgePage';
import { Login } from './Login';
import { ProbePage } from './ProbePage';
import { UsagePage } from './UsagePage';

type View = 'knowledge' | 'graph' | 'probe' | 'chat' | 'usage' | 'data' | 'risk' | 'rl' | 'arch';
type Page = { path: string; label: string; icon: IconName; title: string; lead: string };
const PAGES: Record<View, Page> = {
  knowledge: { path: '', label: 'Tri thức', icon: 'knowledge', title: 'Tri thức',
    lead: 'Thêm một PDF là đủ: hệ thống tự đọc, chia đoạn, tạo vector và ghi vào Neo4j. Xong là trang hỏi đáp dùng được ngay.' },
  graph: { path: 'do-thi', label: 'Đồ thị', icon: 'graph', title: 'Đồ thị tri thức',
    lead: 'Các khái niệm và quan hệ trong Neo4j. Knowledge Graph Agent đọc đúng những dòng này khi trả lời.' },
  probe: { path: 'thu-tim', label: 'Thử tìm', icon: 'search', title: 'Thử tìm tài liệu',
    lead: 'Gõ một câu hỏi để xem hệ thống chọn đoạn nào và vì sao. Dùng sau khi thêm PDF để biết nó đã được dùng chưa.' },
  chat: { path: 'hoi-thu', label: 'Hỏi thử', icon: 'chat', title: '', lead: '' },
  usage: { path: 'thong-ke', label: 'Thống kê', icon: 'stats', title: 'Thống kê lượt hỏi',
    lead: 'Chỉ đếm số lượt trên trang người dùng. Không lưu câu hỏi, chỉ số sức khỏe hay địa chỉ máy.' },
  data: { path: 'du-lieu', label: 'Dữ liệu và mô hình', icon: 'data', title: 'Dữ liệu và mô hình',
    lead: 'Các mô hình đang chạy học từ đâu và đúng đến mức nào.' },
  risk: { path: 'mo-hinh', label: 'Đánh giá mô hình', icon: 'gauge', title: 'Đánh giá mô hình',
    lead: 'Thử bốn mô hình phân loại trên hồ sơ giả lập. Kết quả cho biết hồ sơ giống nhóm nào trong dữ liệu khảo sát, không phải chẩn đoán.' },
  rl: { path: 'lo-trinh', label: 'Mô phỏng RL', icon: 'route', title: 'Mô phỏng RL',
    lead: 'Mô hình DQN chọn chủ đề sức khỏe nên học tiếp, dựa trên những gì người học giả lập chưa nắm.' },
  arch: { path: 'kien-truc', label: 'Kiến trúc', icon: 'layers', title: 'Kiến trúc hệ thống',
    lead: 'Coordinator (LangGraph) nhận câu hỏi rồi gọi lần lượt các Agent cần thiết. Chọn một Agent để xem việc của nó.' }
};
const GROUPS: [string, View[]][] = [['Quản lý', ['knowledge', 'graph', 'probe', 'chat', 'usage']], ['Kỹ thuật', ['data', 'risk', 'rl', 'arch']]];
const PATHS = Object.fromEntries(Object.entries(PAGES).map(([v, p]) => [v, p.path])) as Record<View, string>;

function Admin({ onSignOut }: { onSignOut: () => void }) {
  const [view, go] = useHashView(PATHS, 'knowledge');
  const [kind, setKind] = useState<Kind>('nhanes15_research');
  const [dataAnchor, setDataAnchor] = useState<string | undefined>(undefined);
  const health = useHealth();
  const label = healthLabel(health);
  const ollamaDown = health?.services?.ollama === false;
  const chat = useChat(ollamaDown);
  const page = PAGES[view];
  const goData = (anchor?: string) => { setDataAnchor(anchor); go('data'); };
  const anchorDone = useCallback(() => setDataAnchor(undefined), []);

  useEffect(() => {
    document.title = `${page.label} – Quản lý ${APP_NAME}`;
    window.scrollTo(0, 0);
    document.querySelector('.sidebar nav a[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' });
  }, [page.label]);

  return (
    <div className={`app admin app-${view}`}>
      <a className="skip-link" href="#main">Bỏ qua điều hướng, đến nội dung chính</a>
      <div className="sidebar">
        <a className="brand" href="#/"><Mark size={34} /><span>{APP_NAME}<small>Quản lý</small></span></a>
        <nav aria-label="Điều hướng chính">
          {GROUPS.map(([name, views]) => (
            <div key={name} className="nav-group" role="group" aria-label={name}>
              <p aria-hidden="true">{name}</p>
              {views.map(v => (
                <a key={v} href={`#/${PAGES[v].path}`} aria-current={view === v ? 'page' : undefined}>
                  <Icon name={PAGES[v].icon} size={20} /><span>{PAGES[v].label}</span>
                  {v === 'chat' && chat.busy && view !== 'chat' && <i className="nav-busy" aria-label="đang trả lời" />}
                </a>
              ))}
            </div>
          ))}
        </nav>
        <p className={`status status-${label.state}`} role="status"><i aria-hidden="true" /><span>{label.text}</span></p>
        <button type="button" className="linkbutton sign-out" onClick={onSignOut}>Đăng xuất</button>
      </div>

      <main id="main" tabIndex={-1}>
        {view === 'chat' && <Chat chat={chat} ollamaDown={ollamaDown} onGoData={goData} />}
        {page.title && (
          <div className="page">
            <header className="page-head"><h1>{page.title}</h1><p>{page.lead}</p></header>
            {view === 'knowledge' && <KnowledgePage />}
            {view === 'graph' && <GraphPage />}
            {view === 'probe' && <ProbePage />}
            {view === 'usage' && <UsagePage />}
            {view === 'risk' && <Risk kind={kind} setKind={setKind} onGoData={goData} />}
            {view === 'rl' && <Learn />}
            {view === 'arch' && <Architecture onGoData={goData} />}
            {view === 'data' && (
              <DataModels health={health} anchor={dataAnchor} onAnchorDone={anchorDone}
                onTryModel={k => { setKind(k); go('risk'); }} onAsk={() => go('chat')} />
            )}
          </div>
        )}
      </main>
    </div>
  );
}

function Gate() {
  const [state, setState] = useState<'loading' | 'in' | 'out' | 'locked' | 'down'>('loading');
  const check = useCallback(() => {
    call<{ configured: boolean; signed_in: boolean }>('/session')
      .then(s => setState(s.signed_in ? 'in' : s.configured ? 'out' : 'locked')).catch(() => setState('down'));
  }, []);
  useEffect(() => {
    check();
    const onOut = () => setState('out');
    window.addEventListener(SIGNED_OUT, onOut);
    return () => window.removeEventListener(SIGNED_OUT, onOut);
  }, [check]);
  if (state === 'loading') return null;
  if (state === 'in') return <Admin onSignOut={() => { void call('/logout', 'POST').finally(() => setState('out')); }} />;
  return <Login state={state} onDone={check} />;
}

createRoot(document.getElementById('root')!).render(<Gate />);
