/** Trang chủ của trang người dùng: ô hỏi, một câu trả lời thật, và những gì nên hoặc không nên hỏi. */
import React from 'react';
import { AssistantBubble } from './AssistantBubble';
import { Composer, STARTERS } from './Chat';
import { Icon } from './Icon';
import { SAMPLE, SAMPLE_DATE, SAMPLE_QUESTION } from './homeSample.ts';
import type { ChatApi } from './useChat.ts';

const LIMITS: [string, string][] = [
  ['Không khám bệnh', 'Một lần đo chưa đủ để kết luận. Chỉ số bất thường thì bạn vẫn cần đi xét nghiệm lại.'],
  ['Không nói liều thuốc', 'Thuốc và liều dùng do bác sĩ đang điều trị quyết định.'],
  ['Không thay cấp cứu', 'Hôn mê, co giật, khó thở: gọi 115 ngay, đừng chờ câu trả lời ở đây.']
];

export function Home({ chat, ollamaDown, onAsk }: { chat: ChatApi; ollamaDown: boolean; onAsk: () => void }) {
  return (
    <div className="home">
      <section className="hero">
        <h1>Hỏi về bệnh tiểu{'\u00a0'}đường</h1>
        <p>Kể triệu chứng, chỉ số xét nghiệm hay điều bạn đang băn khoăn.</p>
        <Composer chat={chat} ollamaDown={ollamaDown} id="home-question" placeholder="HbA1c 6,1% có đáng lo không?" onSent={onAsk} />
        <div className="hero-chips">
          {STARTERS.slice(0, 3).map(s => (
            <button type="button" key={s.question} disabled={ollamaDown || chat.busy} onClick={() => { chat.send(s.question); onAsk(); }}>{s.title}</button>
          ))}
        </div>
      </section>

      <section className="sample" aria-labelledby="sample-title">
        <h2 id="sample-title">Một câu trả lời, ghi lại ngày {SAMPLE_DATE}</h2>
        <div className="sample-chat">
          <div className="chat-row user"><div className="chat-bubble"><div className="chat-text">{SAMPLE_QUESTION}</div></div></div>
          <AssistantBubble turn={SAMPLE} streaming={false} canRetry={false} onRetry={() => {}} />
        </div>
      </section>

      <section className="band" aria-labelledby="ask-title">
        <h2 id="ask-title">Bạn có thể hỏi</h2>
        <div className="starters">
          {STARTERS.map(s => (
            <button type="button" key={s.question} disabled={ollamaDown || chat.busy} onClick={() => { chat.send(s.question); onAsk(); }}>
              <span className="starter-icon"><Icon name={s.icon} size={22} /></span>
              <span><strong>{s.title}</strong>{s.question}</span>
            </button>
          ))}
        </div>
      </section>

      <section className="band limits-band" aria-labelledby="limit-title">
        <h2 id="limit-title">Project Diabetes không làm thay bác sĩ</h2>
        <dl>{LIMITS.map(([name, text]) => <div key={name}><dt>{name}</dt><dd>{text}</dd></div>)}</dl>
      </section>
    </div>
  );
}
