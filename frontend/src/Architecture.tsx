/** SCR-5 Kiến trúc: danh sách Agent bấm được, đường đi của một câu hỏi, và hai nguồn tri thức nuôi các Agent. */
import React, { useState } from 'react';
import { t } from './copy.ts';
import { AGENTS, type AgentKey } from './agents.ts';
import { AgentList } from './AgentList';
import { Icon } from './Icon';

const FLOW: [string, string][] = [
  ['Kiểm tra an toàn', 'Có dấu hiệu nguy hiểm thì dừng và báo ngay.'],
  ['Lập kế hoạch', 'Planner đọc các chỉ số trong câu hỏi và chọn công cụ.'],
  ['Chạy công cụ', 'LangGraph chạy lần lượt: tính toán, mô hình dự đoán, tìm tài liệu, tra đồ thị, gợi ý chủ đề.'],
  ['Viết câu trả lời', 'Response Agent chỉ dùng tài liệu và kết quả công cụ, viết bằng lời dễ hiểu.'],
  ['Soát lại', 'Câu nào có con số không khớp tài liệu thì bị bỏ trước khi gửi.']
];

export function Architecture({ onGoData }: { onGoData: (anchor?: string) => void }) {
  const [picked, setPicked] = useState<AgentKey>('planner');
  const agent = AGENTS.find(a => a.key === picked)!;
  return (
    <div className="arch">
      <section className="arch-top" aria-label="Các Agent">
        <AgentList picked={picked} onPick={setPicked} />
        <div className="arch-card" aria-live="polite">
          <Icon name={agent.key} size={34} />
          <h2>{agent.label}</h2>
          <p className="arch-tech">{agent.tech}</p>
          <p>{agent.desc}</p>
          <p className="arch-reads"><strong>Đọc từ:</strong> {agent.reads}</p>
        </div>
      </section>

      <section aria-labelledby="arch-flow">
        <h2 id="arch-flow">Một câu hỏi đi qua đâu</h2>
        <ol className="flow">{FLOW.map(([name, text]) => <li key={name}><strong>{name}</strong><p>{text}</p></li>)}</ol>
      </section>

      <section aria-labelledby="arch-know">
        <h2 id="arch-know">Hệ thống học từ đâu</h2>
        <div className="feeds">
          <div>
            <Icon name="data" size={30} /><h3>Dữ liệu khảo sát</h3>
            <p>NHANES, BRFSS và UCI huấn luyện các mạng học sâu CNN 1D và MLP. Prediction Agent dùng các mô hình này.</p>
          </div>
          <div>
            <Icon name="graph" size={30} /><h3>Tài liệu y khoa trong Neo4j</h3>
            <p>Hướng dẫn của Bộ Y tế, WHO, ADA, CDC và NIDDK. {t('arch.kb.desc')}.</p>
          </div>
        </div>
        <p><button type="button" className="linkbutton" onClick={() => onGoData()}>{t('arch.toData')}</button></p>
      </section>
    </div>
  );
}
