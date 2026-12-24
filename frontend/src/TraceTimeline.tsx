/** Mục "Các bước xử lý" dưới câu trả lời: các Agent đã chạy, điểm mô hình, tài liệu đã đọc. Đóng sẵn. */
import React from 'react';
import type { ChatTurn } from './types';
import { t } from './copy.ts';
import { answerOutcome } from './trace.ts';
import { predictionOf } from './agents.ts';
import { AgentSteps } from './AgentSteps';
import { ScoreScale } from './ScoreScale';
import { SourceGroups } from './SourceGroups';

export function TraceTimeline({ turn, onGoData }: { turn: ChatTurn; onGoData: (anchor: string) => void }) {
  const trace = turn.trace ?? [];
  const prediction = predictionOf(trace);
  return (
    <details className="chat-trace">
      <summary>{t('trace.summary')}</summary>
      <AgentSteps trace={trace} />
      {prediction && (
        <figure className="chat-score">
          <figcaption>Điểm của {prediction.model} trên dữ liệu khảo sát NHANES, không phải chẩn đoán</figcaption>
          <ScoreScale score={prediction.score} threshold={prediction.threshold} />
          {prediction.second && (
            <>
              <figcaption>Ý kiến thứ hai từ gradient boosting: {prediction.second.agree ? 'cùng kết luận' : 'khác kết luận, nên câu trả lời nói là chưa chắc'}</figcaption>
              <ScoreScale score={prediction.second.score} threshold={prediction.second.threshold} />
            </>
          )}
        </figure>
      )}
      {answerOutcome(trace).kind !== 'links-only' && <SourceGroups sources={turn.sources ?? []} />}
      <button type="button" className="linkbutton trace-more" onClick={() => onGoData('data-assistant')}>{t('trace.more')}</button>
    </details>
  );
}
