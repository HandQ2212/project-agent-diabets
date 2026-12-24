/** Một lượt trả lời: lời bác sĩ, và ở trang quản lý thêm mục "Các bước xử lý" đóng sẵn. */
import React from 'react';
import type { ChatTurn } from './types';
import { t } from './copy.ts';
import { answerOutcome, needsEmergencyCall } from './trace.ts';
import { TraceTimeline } from './TraceTimeline';
import { SourceGroups } from './SourceGroups';
import { AnswerText } from './AnswerText';
import { Mark } from './AgentList';
import { Icon } from './Icon';

type Props = {
  turn: ChatTurn;
  /** Lượt đang stream (chưa `done`, chưa lỗi/dừng). */
  streaming: boolean;
  /** Hiện nút Thử lại cho lượt lỗi cuối khi không bận. */
  canRetry: boolean;
  onRetry: () => void;
  /** Chỉ trang quản lý truyền vào: hiện mục "Các bước xử lý". */
  onGoData?: (anchor: string) => void;
  /** Điền câu hỏi gợi ý của Learning Agent vào ô nhập (không tự gửi). Chỉ lượt cuối. */
  onSuggest?: (question: string) => void;
};

export function AssistantBubble({ turn, streaming, canRetry, onRetry, onGoData, onSuggest }: Props) {
  const finished = !!turn.done && !turn.error;
  const outcome = answerOutcome(finished ? turn.trace : undefined);
  const kind = finished ? outcome.kind : null;
  const emergency = finished && needsEmergencyCall(outcome);
  const talk = kind === 'conversation' || kind === 'rule-blocked';
  const cls = ['chat-bubble', turn.error ? 'chat-error' : '', emergency ? 'chat-safety' : ''].filter(Boolean).join(' ');

  return (
    <div className="chat-row assistant">
      <span className="chat-avatar" aria-hidden="true"><Mark size={36} /></span>
      <div className={cls}>
        {emergency && <strong className="chat-safety-title">{t('safety.title.emergency')}</strong>}
        {turn.content && <AnswerText text={turn.content} />}
        {emergency && <a className="chat-call" href="tel:115"><Icon name="phone" />{t('safety.call')}</a>}
        {turn.stopped && <small className="chat-stopped">{t('chat.stopped')}</small>}
        {turn.error && (
          <div className="chat-error-msg">
            <span>{turn.error}</span>
            {canRetry && <button type="button" className="chat-retry" onClick={onRetry}>Thử lại</button>}
          </div>
        )}
        {kind === 'links-only' && <SourceGroups sources={turn.sources ?? []} />}
        {finished && onSuggest && turn.suggestion && (
          <div className="chat-suggest">
            <small>{t('chat.suggest')}</small>
            <button type="button" className="pill" onClick={() => onSuggest(turn.suggestion!.question)}>{turn.suggestion.question}</button>
          </div>
        )}
        {finished && !talk && <small className="chat-disclaimer">{t('chat.disclaimer')}</small>}
        {onGoData && finished && !!turn.trace?.length && kind !== 'conversation' && <TraceTimeline turn={turn} onGoData={onGoData} />}
        {streaming && turn.content !== '' && <small className="chat-writing" aria-hidden="true"><i /><i /><i />{t('pending.writing')}</small>}
      </div>
    </div>
  );
}
