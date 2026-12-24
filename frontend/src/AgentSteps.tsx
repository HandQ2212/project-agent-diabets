/** Danh sách bước của một lượt trả lời (đã gộp theo Agent); `next` là bước đang chạy theo máy chủ. */
import React from 'react';
import { t } from './copy.ts';
import { groupTrace } from './trace.ts';
import { AGENTS, agentOfNode, agentOfName, type SegState } from './agents.ts';
import { Icon, type IconName } from './Icon';

const ICONS: Record<Exclude<SegState, 'idle' | 'run'>, IconName> = { ok: 'check', skip: 'minus', warn: 'warn', blocked: 'x' };

export function AgentSteps({ trace, next }: { trace: string[]; next?: string | null }) {
  const running = agentOfNode(next);
  const steps = groupTrace(trace).filter(s => !(running && agentOfName(s.name) === running));
  const run = AGENTS.find(a => a.key === running);
  return (
    <ol className="steps" aria-label={t('trace.listLabel')}>
      {steps.map((s, i) => {
        const state = s.status === 'none' ? 'ok' : s.status;
        return (
          <li key={i} className={`step step-${state}`}>
            <span className="step-dot"><Icon name={ICONS[state]} size={14} /></span>
            <div>
              <strong>{s.label}</strong>{s.subtitle && <small>{s.subtitle}</small>}
              {s.details.map((d, j) => <p key={j}>{d}</p>)}
            </div>
          </li>
        );
      })}
      {run && (
        <li className="step step-run">
          <span className="step-dot" />
          <div><strong>{run.label}</strong><small>{run.tech}</small><p>Đang chạy…</p></div>
        </li>
      )}
    </ol>
  );
}
