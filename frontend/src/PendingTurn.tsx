/**
 * SCR-1.C1: lượt đang chờ chữ đầu tiên (design 2b, 3a-1, Q3). Các bước đến từ sự kiện `stage` của máy chủ;
 * máy chủ cũ không gửi thì chỉ hiện tiêu đề và đồng hồ, KHÔNG giả tiến độ.
 * Thông báo cho screen reader đi qua `#chat-status` của trang cha (container này aria-hidden).
 */
import React, { useEffect, useRef, useState } from 'react';
import { t } from './copy.ts';
import { pendingLevel, SHOW_ELAPSED_MS } from './chatState.ts';
import { AGENTS, agentOfNode } from './agents.ts';
import { Mark } from './AgentList';
import { AgentSteps } from './AgentSteps';
import type { LiveRun } from './useChat.ts';

type Props = {
  /** `performance.now()` lúc gửi. */
  startedAt: number;
  live: LiveRun | null;
  /** Gọi đúng 1 lần khi vượt 10 s (trang cha đọc `status.slow`). */
  onSlow?: () => void;
};

export function PendingTurn({ startedAt, live, onSlow }: Props) {
  const [now, setNow] = useState(() => performance.now());
  const slowSent = useRef(false);

  useEffect(() => {
    const id = window.setInterval(() => setNow(performance.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const elapsed = Math.max(0, now - startedAt);
  const level = pendingLevel(elapsed);

  useEffect(() => {
    if (level !== 'checking' && !slowSent.current) {
      slowSent.current = true;
      onSlow?.();
    }
  }, [level, onSlow]);

  const running = AGENTS.find(a => a.key === agentOfNode(live?.next));
  return (
    <div className="chat-row assistant">
      <span className="chat-avatar pulse" aria-hidden="true"><Mark size={36} /></span>
      <div className="chat-bubble pending" aria-hidden="true">
        <div className="pending-head">
          <strong>{running ? running.label : t('pending.title')}</strong>
          {elapsed >= SHOW_ELAPSED_MS && <span className="pending-elapsed">{t('pending.elapsed', { s: Math.floor(elapsed / 1000) })}</span>}
        </div>
        {live && <div className="pending-steps"><AgentSteps trace={live.trace} next={live.next} /></div>}
        {level === 'slow' && <p className="pending-hint">{t('pending.slow')}</p>}
        {level === 'very-slow' && <p className="pending-hint">{t('pending.verySlow')}</p>}
      </div>
    </div>
  );
}
