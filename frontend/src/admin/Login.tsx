import React, { useState } from 'react';
import { Mark } from '../AgentList';
import { APP_NAME } from '../brand.ts';
import { call, message } from './api.ts';

const NOTE = {
  locked: 'Trang quản lý đang khoá vì chưa có mật khẩu. Đặt ADMIN_PASSWORD trong file .env, rồi chạy docker compose up -d.',
  down: 'Không kết nối được máy chủ. Kiểm tra Docker đang chạy rồi tải lại trang.'
};

export function Login({ state, onDone }: { state: 'out' | 'locked' | 'down'; onDone: () => void }) {
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try { await call('/login', 'POST', { password }); onDone(); } catch (err) { setError(message(err)); setBusy(false); }
  };
  return (
    <main className="login">
      <form onSubmit={submit}>
        <Mark size={44} />
        <h1>Quản lý {APP_NAME}</h1>
        {state !== 'out' ? <p className="error" role="alert">{NOTE[state]}</p> : (
          <>
            <input type="text" name="username" value="quan-ly" autoComplete="username" readOnly hidden />
            <label htmlFor="password">Mật khẩu</label>
            <input id="password" type="password" autoComplete="current-password" autoFocus required value={password} onChange={e => setPassword(e.target.value)} />
            {error && <p className="error" role="alert">{error}</p>}
            <button className="primary" disabled={busy || !password}>Đăng nhập</button>
            <p className="hint">Mật khẩu nằm ở dòng ADMIN_PASSWORD trong file .env.</p>
          </>
        )}
      </form>
    </main>
  );
}
