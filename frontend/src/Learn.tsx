/** SCR-4 Mô phỏng RL: chính sách DQN chọn chủ đề kế tiếp, người dùng đánh dấu đã học để đi hết lộ trình. */
import React, { useState } from 'react';
import type { Answer } from './types';
import { friendlyError, postApi } from './api';
import { AgentSteps } from './AgentSteps';
import { Icon, type IconName } from './Icon';

/** Thứ tự = chỉ số hành động của DQN (ml.rl.TOPICS). */
const TOPICS: { name: string; icon: IconName }[] = [
  { name: 'Tổng quan về bệnh đái tháo đường', icon: 'knowledge' },
  { name: 'Ăn uống cân bằng và kiểm soát carbohydrate', icon: 'data' },
  { name: 'Vận động thể chất và luyện tập thể thao', icon: 'prediction' },
  { name: 'Theo dõi đường huyết và tự chăm sóc', icon: 'gauge' }
];

export function Learn() {
  const [needs, setNeeds] = useState([1, 1, 1, 1]);
  const [path, setPath] = useState<number[]>([]);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function suggest(next: number[]) {
    setBusy(true);
    setError('');
    try { setAnswer(await postApi('learning', { needs: next })); }
    catch (e) { setAnswer(null); setError(friendlyError(e)); }
    finally { setBusy(false); }
  }
  const toggle = (i: number) => {
    setNeeds(needs.map((v, j) => (j === i ? 1 - v : v)));
    setPath(path.filter(p => p !== i));
    setAnswer(null);
  };
  const learned = (i: number) => {
    const next = needs.map((v, j) => (j === i ? 0 : v));
    setNeeds(next);
    setPath([...path, i]);
    void suggest(next);
  };
  const restart = () => { setNeeds([1, 1, 1, 1]); setPath([]); setAnswer(null); setError(''); };

  const current = answer && answer.status !== 'completed' ? answer.action ?? -1 : -1;
  return (
    <div className="split">
      <section aria-labelledby="needs-title">
        <h2 id="needs-title">Người học giả lập còn thiếu gì?</h2>
        <p>Đánh dấu các chủ đề người học <strong>chưa nắm vững</strong>. Đây là trạng thái đưa vào mô hình DQN.</p>
        <div className="topics">
          {TOPICS.map((topic, i) => (
            <label className="topic" key={topic.name}>
              <input type="checkbox" checked={Boolean(needs[i])} disabled={busy} onChange={() => toggle(i)} />
              <Icon name={topic.icon} size={24} /><span>{topic.name}</span><i aria-hidden="true"><Icon name="check" size={16} /></i>
            </label>
          ))}
        </div>
        <button type="button" className="primary" disabled={busy} onClick={() => suggest(needs)}>
          {busy ? 'Đang suy luận chính sách…' : 'Chạy đề xuất DQN'}<Icon name="right" />
        </button>
        {error && <div className="error" role="alert">{error}</div>}
        <p className="hint">DQN là mô hình học tăng cường: qua nhiều lượt mô phỏng, nó học cách chọn chủ đề giúp người học tiến bộ nhiều nhất.</p>
      </section>

      <aside className="outcome-panel" aria-live="polite">
        <h2>Lộ trình</h2>
        {!answer && !path.length ? (
          <p className="panel-hint">Bấm “Chạy đề xuất DQN”. Sau mỗi chủ đề, đánh dấu đã học để xem mô hình chọn gì tiếp theo.</p>
        ) : (
          <ol className="path">
            {path.map(i => <li key={i} className="path-done"><span><Icon name="check" size={16} /></span><p>{TOPICS[i].name}<small>Đã học</small></p></li>)}
            {current >= 0 && (
              <li className="path-now">
                <span><Icon name={TOPICS[current].icon} size={18} /></span>
                <div>
                  <p>{TOPICS[current].name}<small>Chủ đề nên học tiếp</small></p>
                  {answer?.policy_overridden && <p className="rl-note">Luật an toàn đã điều chỉnh đề xuất của mô hình DQN.</p>}
                  <button type="button" className="btn-quiet" disabled={busy} onClick={() => learned(current)}><Icon name="check" size={18} />Đã học xong, chọn tiếp</button>
                </div>
              </li>
            )}
            {answer?.status === 'completed' && <li className="path-end"><span><Icon name="learning" size={18} /></span><p>Đã học hết 4 chủ đề<small>Không cần gợi ý thêm</small></p></li>}
          </ol>
        )}
        {!!answer?.trace?.length && <details className="chat-trace"><summary>Agent đã làm gì</summary><AgentSteps trace={answer.trace} /></details>}
        {!!path.length && <button type="button" className="linkbutton" disabled={busy} onClick={restart}>Làm lại từ đầu</button>}
        <p className="disclaimer">Đây là mô phỏng học tập, không phải chỉ định điều trị.</p>
      </aside>
    </div>
  );
}
