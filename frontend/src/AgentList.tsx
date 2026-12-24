/** Danh sách tám Agent (chưa chạy) và dấu hiệu nhỏ của Project Diabetes. */
import React from 'react';
import { AGENTS, type AgentKey } from './agents.ts';
import { Icon } from './Icon';

/** Có `onPick` thì mỗi dòng là một nút chọn (trang Kiến trúc); không có thì chỉ để đọc. */
export function AgentList({ picked, onPick }: { picked?: AgentKey; onPick?: (key: AgentKey) => void }) {
  return (
    <ol className="agents">
      {AGENTS.map(a => {
        const row = <><Icon name={a.key} size={20} /><span><strong>{a.label}</strong><small>{a.tech}</small></span></>;
        return (
          <li key={a.key}>
            {onPick
              ? <button type="button" className="agent" aria-pressed={picked === a.key} onClick={() => onPick(a.key)}>{row}</button>
              : <div className="agent">{row}</div>}
          </li>
        );
      })}
    </ol>
  );
}

/** Giọt nước trong bong bóng thoại: câu hỏi về đường huyết. */
export function Mark({ size = 34 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden="true" className="mark">
      <path className="m-box" d="M9 2h22a7 7 0 0 1 7 7v18a7 7 0 0 1-7 7H18l-8 5.200V34H9a7 7 0 0 1-7-7V9a7 7 0 0 1 7-7z" />
      <path className="m-drop" d="M20 7.500c4.500 5 7 8.400 7 11.800a7 7 0 0 1-14 0c0-3.400 2.500-6.800 7-11.800z" />
    </svg>
  );
}
