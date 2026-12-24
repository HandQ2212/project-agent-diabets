/** SCR-3 Đánh giá mô hình: nhập hồ sơ giả lập, xem điểm của mô hình so với ngưỡng. */
import React, { useEffect, useRef, useState } from 'react';
import type { Answer } from './types';
import { friendlyError, postApi } from './api';
import { t } from './copy.ts';
import { AgentSteps } from './AgentSteps';
import { Icon } from './Icon';
import { ScoreScale } from './ScoreScale';
import { nhanes15Groups, nhanesBasicFields, fieldHint, type NumberField } from './formSpec';

export type Kind = 'symptoms' | 'brfss' | 'nhanes_research' | 'nhanes15_research';

const symptoms: [string, string, string][] = [
  ['polyuria', 'Đi tiểu nhiều (Polyuria)', 'Đi tiểu thường xuyên hơn bình thường, đặc biệt vào ban đêm'],
  ['polydipsia', 'Khát nước nhiều (Polydipsia)', 'Cảm giác khô miệng và khát nước liên tục dù uống nhiều'],
  ['sudden_weight_loss', 'Sụt cân đột ngột', 'Giảm cân nhanh chóng không rõ lý do trong thời gian ngắn'],
  ['weakness', 'Mệt mỏi suy nhược', 'Cảm giác kiệt sức, uể oải kéo dài không hồi phục khi nghỉ ngơi'],
  ['polyphagia', 'Ăn nhiều / Nhanh đói (Polyphagia)', 'Cảm giác đói cồn cào liên tục dù vừa ăn xong'],
  ['genital_thrush', 'Nhiễm nấm sinh dục', 'Ngứa ngáy, khó chịu hoặc viêm nhiễm nấm tái diễn'],
  ['visual_blurring', 'Nhìn mờ thoáng qua', 'Thị lực giảm sút, mắt mờ không ổn định'],
  ['itching', 'Ngứa da toàn thân', 'Khô ngứa râm ran trên da khó chịu'],
  ['irritability', 'Dễ cáu gắt / Thay đổi tâm trạng', 'Tâm trạng thất thường, dễ bực bội, khó chịu'],
  ['delayed_healing', 'Vết thương lâu lành', 'Vết trầy xước, đứt tay hoặc loét mất nhiều tuần mới khỏi'],
  ['partial_paresis', 'Yếu cơ / Liệt nhẹ', 'Cảm giác yếu sức ở một nhóm cơ hoặc bàn tay, bàn chân'],
  ['muscle_stiffness', 'Cứng cơ', 'Căng cứng các cơ, đặc biệt khi thức dậy vào buổi sáng'],
  ['alopecia', 'Rụng tóc', 'Tóc rụng nhiều bất thường từng mảng hoặc rải rác'],
  ['obesity', 'Béo phì / Thừa cân', 'Thừa cân rõ rệt hoặc vòng bụng lớn']
];

const brfssOptions: Record<string, [string, string][]> = {
  _AGEG5YR: [
    ['1', '18–24 tuổi'],
    ['2', '25–29 tuổi'],
    ['3', '30–34 tuổi'],
    ['4', '35–39 tuổi'],
    ['5', '40–44 tuổi'],
    ['6', '45–49 tuổi'],
    ['7', '50–54 tuổi'],
    ['8', '55–59 tuổi'],
    ['9', '60–64 tuổi'],
    ['10', '65–69 tuổi'],
    ['11', '70–74 tuổi'],
    ['12', '75–79 tuổi'],
    ['13', '80 tuổi trở lên']
  ],
  SEXVAR: [
    ['1', 'Nam'],
    ['2', 'Nữ']
  ],
  _SMOKER3: [
    ['1', 'Hút thuốc hằng ngày'],
    ['2', 'Hút thuốc một số ngày'],
    ['3', 'Đã từng hút nhưng đã bỏ'],
    ['4', 'Chưa từng hút thuốc']
  ],
  _TOTINDA: [
    ['1', 'Có (vận động ngoài giờ làm việc)'],
    ['2', 'Không (chủ yếu tĩnh tại)']
  ]
};

const brfssLabels: Record<string, { label: string; hint: string }> = {
  _AGEG5YR: { label: 'Nhóm tuổi (BRFSS CDC)', hint: 'Phân nhóm 5 năm theo chuẩn khảo sát y tế BRFSS' },
  SEXVAR: { label: 'Giới tính sinh học', hint: 'Theo khai báo trong khảo sát y tế' },
  _SMOKER3: { label: 'Tình trạng hút thuốc', hint: 'Đã hút ít nhất 100 điếu thuốc trong đời và mức độ hiện tại' },
  _TOTINDA: { label: 'Hoạt động thể chất (30 ngày qua)', hint: 'Có tham gia bài tập, đi bộ, chạy hoặc thể thao ngoài giờ làm' }
};

const DATASETS: [Kind, string, string][] = [
  ['nhanes15_research', 'NHANES đầy đủ', '15 chỉ số'],
  ['nhanes_research', 'NHANES rút gọn', '4 chỉ số'],
  ['brfss', 'BRFSS', 'lối sống'],
  ['symptoms', 'UCI', 'triệu chứng']
];

const symptomSample = (on: string[]) => Object.fromEntries(symptoms.map(([k]) => [k, on.includes(k) ? 'yes' : 'no']));

/** Hồ sơ giả lập để thử nhanh; số tự đặt, không lấy từ người thật. */
const SAMPLES: Record<Kind, [string, Record<string, string>][]> = {
  nhanes15_research: [
    ['Đường huyết cao', { RIAGENDR: '1', RIDAGEYR: '58', BMXWT: '84', BMXHT: '168', BMXWAIST: '102', BPXSY1: '142', BPXDI1: '86', LBXGLU: '148', LBXGH: '7.4', LBXTC: '212', LBDHDD: '41', LBXTR: '190', LBXSATSI: '34', LBXSCR: '0.95' }],
    ['Chỉ số bình thường', { RIAGENDR: '2', RIDAGEYR: '34', BMXWT: '55', BMXHT: '160', BMXWAIST: '72', BPXSY1: '114', BPXDI1: '72', LBXGLU: '90', LBXGH: '5.2', LBXTC: '175', LBDHDD: '58', LBXTR: '85', LBXSATSI: '18', LBXSCR: '0.7' }]
  ],
  nhanes_research: [
    ['Đường huyết cao', { RIDAGEYR: '55', BMXBMI: '31', LBXGLU: '135', LBXGH: '6.9' }],
    ['Chỉ số bình thường', { RIDAGEYR: '34', BMXBMI: '21.5', LBXGLU: '90', LBXGH: '5.2' }]
  ],
  brfss: [
    ['Ít vận động, thừa cân', { weight_kg: '88', height_cm: '167', _AGEG5YR: '10', SEXVAR: '1', _SMOKER3: '3', _TOTINDA: '2' }],
    ['Trẻ, hay vận động', { weight_kg: '56', height_cm: '163', _AGEG5YR: '3', SEXVAR: '2', _SMOKER3: '4', _TOTINDA: '1' }]
  ],
  symptoms: [
    ['Nhiều triệu chứng', { age: '52', gender: 'male', ...symptomSample(['polyuria', 'polydipsia', 'sudden_weight_loss', 'weakness', 'visual_blurring']) }],
    ['Không triệu chứng', { age: '30', gender: 'female', ...symptomSample([]) }]
  ]
};

const bmiOf = (kg: string, cm: string) => Number(kg) / (Number(cm) / 100) ** 2;
const bmiOk = (bmi: number) => Number.isFinite(bmi) && bmi >= 10 && bmi <= 100;

type Props = { kind: Kind; setKind: (k: Kind) => void; onGoData: (anchor: string) => void };

export function Risk({ kind, setKind, onGoData }: Props) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState('');
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const errorRef = useRef<HTMLDivElement>(null);
  const resultHead = useRef<HTMLHeadingElement>(null);

  useEffect(() => { if (error) errorRef.current?.focus(); }, [error]);
  useEffect(() => {
    if (!answer) return;
    resultHead.current?.focus({ preventScroll: true });
    resultHead.current?.scrollIntoView({ block: 'nearest' });
  }, [answer]);

  const set = (key: string, value: string) => { setValues({ ...values, [key]: value }); setAnswer(null); };
  const switchKind = (k: Kind) => {
    if (k === kind) return;
    setNotice(Object.values(values).some(v => v !== '') ? 'Đã chuyển bộ dữ liệu, các ô đã nhập được xóa.' : '');
    setKind(k);
    setValues({});
    setAnswer(null);
    setError('');
  };
  const fill = (label: string, sample: Record<string, string>) => {
    setValues(sample);
    setAnswer(null);
    setError('');
    setNotice(`Đã điền hồ sơ giả lập “${label}”.`);
  };

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    let features: Record<string, string | number> = values;
    if (kind === 'brfss') {
      const { weight_kg, height_cm, ...rest } = values;
      features = { ...rest, _BMI5: bmiOf(weight_kg, height_cm) };
    } else if (kind === 'nhanes15_research') features = { ...values, BMXBMI: bmiOf(values.BMXWT, values.BMXHT) };
    const bmi = features._BMI5 ?? (kind === 'nhanes15_research' ? features.BMXBMI : undefined);
    setAnswer(null);
    setNotice('');
    if (typeof bmi === 'number' && !bmiOk(bmi)) {
      setError('BMI tính từ cân nặng và chiều cao cần nằm trong khoảng 10–100. Vui lòng kiểm tra lại hai ô đó.');
      return;
    }
    setBusy(true);
    setError('');
    try { setAnswer(await postApi('predict', { kind, features })); }
    catch (err) { setError(friendlyError(err)); }
    finally { setBusy(false); }
  }

  const select = (name: string, choices: [string, string][]) => (
    <select required value={values[name] || ''} onChange={e => set(name, e.target.value)}>
      <option value="" disabled>Chọn…</option>
      {choices.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
  const number = (key: string, label: string, min: number, max: number, step: string, unit: string, hint: string) => (
    <label key={key}>
      <span>{label}</span>
      <span className="unit"><input type="number" inputMode="decimal" min={min} max={max} step={step} required value={values[key] || ''} onChange={e => set(key, e.target.value)} /><i>{unit}</i></span>
      <small className="field-hint">{hint}</small>
    </label>
  );
  // Đơn vị đã nằm cạnh ô nhập nên bỏ khỏi nhãn.
  const field = (x: NumberField) => number(x.key, x.label.replace(/ \([^)]*\)$/, ''), x.min, x.max, x.step, x.unit, fieldHint(x));
  const choice = (key: string, label: string, hint: string, choices: [string, string][]) => (
    <label key={key}><span>{label}</span>{select(key, choices)}{hint && <small className="field-hint">{hint}</small>}</label>
  );

  const threshold = answer?.threshold ?? 0.5;
  const nhanes = kind === 'nhanes_research' || kind === 'nhanes15_research';
  return (
    <div className="split">
      <section aria-label="Biểu mẫu hồ sơ">
        <div className="segmented" role="group" aria-label="Chọn bộ dữ liệu">
          {DATASETS.map(([k, name, sub]) => (
            <button type="button" key={k} aria-pressed={kind === k} onClick={() => switchKind(k)}><strong>{name}</strong><small>{sub}</small></button>
          ))}
        </div>
        <div className="samples">
          <span>Điền nhanh hồ sơ giả lập:</span>
          {SAMPLES[kind].map(([label, sample]) => <button type="button" className="btn-quiet" key={label} onClick={() => fill(label, sample)}>{label}</button>)}
        </div>
        <p className="form-notice" role="status">{notice}</p>

        <form className="risk-form" onSubmit={submit}>
          {kind === 'nhanes15_research' && nhanes15Groups.map(g => (
            <fieldset key={g.legend}>
              <legend>{g.legend}</legend>
              <div className="formgrid">
                {g.legend === 'Thông tin chung' && choice('RIAGENDR', 'Giới tính', 'Theo khảo sát NHANES', [['1', 'Nam'], ['2', 'Nữ']])}
                {g.fields.map(field)}
              </div>
            </fieldset>
          ))}
          {kind === 'nhanes_research' && <div className="formgrid">{nhanesBasicFields.map(field)}</div>}
          {kind === 'brfss' && (
            <div className="formgrid">
              {number('weight_kg', 'Cân nặng', 1, 500, '0.1', 'kg', 'Dùng để tính BMI')}
              {number('height_cm', 'Chiều cao', 1, 300, '0.1', 'cm', 'Dùng để tính BMI')}
              {Object.entries(brfssOptions).map(([k, o]) => choice(k, brfssLabels[k].label, brfssLabels[k].hint, o))}
            </div>
          )}
          {kind === 'symptoms' && (
            <div className="formgrid">
              {number('age', 'Tuổi', 1, 120, '1', 'tuổi', 'Từ 1 đến 120')}
              {choice('gender', 'Giới tính sinh học', '', [['male', 'Nam'], ['female', 'Nữ']])}
              {symptoms.map(([k, l, desc]) => choice(k, l, desc, [['yes', 'Có biểu hiện'], ['no', 'Không']]))}
            </div>
          )}
          <button disabled={busy} className="primary" type="submit" aria-describedby={error ? 'form-error' : undefined}>
            {busy ? 'Đang phân tích dữ liệu…' : 'Chạy phân loại mô hình'}<Icon name="right" />
          </button>
        </form>
        {error && <div className="error" id="form-error" role="alert" tabIndex={-1} ref={errorRef}>{error}</div>}
        {nhanes && <p className="hint">Mô hình phân loại câu trả lời khảo sát NHANES Hoa Kỳ về chẩn đoán trước đó; không dự báo bệnh mới, sàng lọc hay chẩn đoán cho cá nhân.</p>}
      </section>

      <aside className="outcome-panel">
        <p className="sr-only" role="status">{answer ? 'Đã có kết quả.' : ''}</p>
        <h2 tabIndex={-1} ref={resultHead}>{answer ? 'Điểm phân loại của mô hình' : 'Kết quả'}</h2>
        {answer?.score === undefined ? (
          <>
            <div className="scale-empty" aria-hidden="true"><div className="scale-track" /></div>
            <p className="panel-hint">Điền đủ các ô rồi chạy mô hình. Điểm nằm trên thang 0 đến 1, vạch đứng là ngưỡng phân loại.</p>
          </>
        ) : (
          <>
            <ScoreScale score={answer.score} threshold={threshold} digits={3} />
            <p className="verdict">{answer.classification
              ? 'Mô hình xếp hồ sơ vào nhóm giống người từng được chẩn đoán đái tháo đường.'
              : 'Mô hình xếp hồ sơ vào nhóm ít giống người từng được chẩn đoán đái tháo đường.'}</p>
            <p>{answer.meaning}</p>
            <p className="rl-note">Điểm này không phải xác suất mắc bệnh và không phải chẩn đoán. Hãy hỏi bác sĩ nếu bạn lo lắng.</p>
            {!!answer.trace?.length && <details className="chat-trace"><summary>Agent đã làm gì</summary><AgentSteps trace={answer.trace} /></details>}
            <p>{t('risk.modelInfo')} <button type="button" className="linkbutton" onClick={() => onGoData(`model-${kind}`)}>{t('risk.modelInfo.link')} →</button></p>
          </>
        )}
        <p className="disclaimer">{answer?.disclaimer || 'Chỉ nhằm mục đích học tập, không phải chẩn đoán hay tư vấn y tế.'}</p>
      </aside>
    </div>
  );
}
