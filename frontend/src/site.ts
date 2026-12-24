/** Phần dùng chung của hai trang: tình trạng dịch vụ và điều hướng bằng hash (`#/hoi-dap`). */
import { useEffect, useState } from 'react';
import type { HealthStatus } from './types';

export type Health = { text: string; state: 'loading' | 'online' | 'offline' };

export function healthLabel(h: HealthStatus | null | undefined): Health {
  if (h === undefined) return { text: 'Đang kiểm tra dịch vụ…', state: 'loading' };
  if (h === null) return { text: 'Không kết nối được máy chủ', state: 'offline' };
  const down = [h.services?.neo4j === false && 'Neo4j', h.services?.ollama === false && 'mô hình ngôn ngữ'].filter(Boolean);
  if (down.length) return { text: `Chưa sẵn sàng: ${down.join(', ')}`, state: 'offline' };
  return h.status === 'ok' ? { text: 'Hệ thống sẵn sàng', state: 'online' } : { text: 'Một số dịch vụ chưa sẵn sàng', state: 'offline' };
}

export function useHealth(): HealthStatus | null | undefined {
  const [health, setHealth] = useState<HealthStatus | null | undefined>(undefined);
  useEffect(() => {
    fetch('/api/health').then(res => res.json()).then(setHealth).catch(() => setHealth(null));
  }, []);
  return health;
}

/** Trang đang mở theo hash; hash không phải đường dẫn (vd liên kết bỏ qua điều hướng) thì giữ nguyên trang. */
export function useHashView<V extends string>(paths: Record<V, string>, home: NoInfer<V>): [V, (view: V) => void] {
  const read = (): V | null => {
    const hash = window.location.hash;
    if (hash && !hash.startsWith('#/')) return null;
    return (Object.keys(paths) as V[]).find(v => paths[v] === hash.slice(2)) ?? home;
  };
  const [view, setView] = useState<V>(() => read() ?? home);
  useEffect(() => {
    const onHash = () => { const v = read(); if (v) setView(v); };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  return [view, v => { window.location.hash = `/${paths[v]}`; }];
}
