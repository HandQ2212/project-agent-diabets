import { useId, useState, type FormEvent } from 'react';
import { evaluateRisk, type RiskInputForm, type RiskPrediction } from '../risk';
import { getPatientId } from '../patient';
import { HttpError } from '../api';

function ShapChart({ prediction }: { prediction: RiskPrediction }) {
  const items = prediction.explanations || [];
  if (items.length === 0) return null;

  const maxVal = Math.max(...items.map(it => Math.abs(it.contribution)), 0.1);
  const W = 640, barH = 26, gap = 12;
  const H = items.length * (barH + gap) + 40;
  const midX = W / 2;

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <h2>Các yếu tố ảnh hưởng chính (Phân tích SHAP)</h2>
      <p className="small muted">
        Biểu thị mức độ từng yếu tố làm tăng (màu đỏ) hoặc giảm (màu xanh) nguy cơ mắc đái tháo đường so với mức trung bình của dân số nghiên cứu.
      </p>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} style={{ marginTop: 16 }} role="img" aria-label="Biểu đồ phân tích SHAP">
        <line x1={midX} y1={10} x2={midX} y2={H - 10} stroke="var(--border)" strokeWidth={1.5} />
        <text x={midX - 10} y={16} textAnchor="end" className="axis" fill="var(--ok)">← Giảm nguy cơ</text>
        <text x={midX + 10} y={16} textAnchor="start" className="axis" fill="var(--danger)">Tăng nguy cơ →</text>
        {items.map((it, idx) => {
          const y = 30 + idx * (barH + gap);
          const barW = (Math.abs(it.contribution) / maxVal) * (midX - 120);
          const isInc = it.direction === 'increase';
          const barX = isInc ? midX : midX - barW;
          const color = isInc ? 'var(--danger)' : 'var(--ok)';
          const textX = isInc ? barX + barW + 8 : barX - 8;
          const textAnchor = isInc ? 'start' : 'end';

          return (
            <g key={it.feature}>
              <text x={midX - 130} y={y + 17} textAnchor="end" fontSize={13} fill="var(--text)" fontWeight={500}>
                {it.label}
              </text>
              <rect x={barX} y={y} width={barW} height={barH} rx={4} fill={color} opacity={0.85} />
              <text x={textX} y={y + 17} textAnchor={textAnchor} fontSize={12} fill="var(--muted)">
                {`${it.value} ${it.unit || ''}`}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function RiskAssessment() {
  const [age, setAge] = useState<number>(45);
  const [sex, setSex] = useState<'male' | 'female'>('male');
  const [height, setHeight] = useState<number>(165);
  const [weight, setWeight] = useState<number>(65);
  const [fpgVal, setFpgVal] = useState<number>(5.4);
  const [fpgUnit, setFpgUnit] = useState<'mg/dL' | 'mmol/L'>('mmol/L');
  const [hba1c, setHba1c] = useState<string>('');
  const [sbp, setSbp] = useState<string>('120');
  const [dbp, setDbp] = useState<string>('80');
  const [smoking, setSmoking] = useState<'never' | 'past' | 'current'>('never');
  const [familyHistory, setFamilyHistory] = useState<boolean>(false);
  const [showAdvanced, setShowAdvanced] = useState<boolean>(false);
  const [alt, setAlt] = useState<string>('');
  const [ast, setAst] = useState<string>('');
  const [tc, setTc] = useState<string>('');
  const [tg, setTg] = useState<string>('');
  const [hdl, setHdl] = useState<string>('');

  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [prediction, setPrediction] = useState<RiskPrediction | null>(null);

  const formId = useId();

  const bmi = height > 0 ? +(weight / Math.pow(height / 100, 2)).toFixed(1) : 0;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setPrediction(null);

    const form: RiskInputForm = {
      age,
      sex,
      height_cm: height,
      weight_kg: weight,
      bmi,
      fpg_value: fpgVal,
      fpg_unit: fpgUnit,
      smoking,
      family_history: familyHistory,
    };

    if (hba1c.trim()) form.hba1c_value = parseFloat(hba1c);
    if (sbp.trim()) form.sbp = parseFloat(sbp);
    if (dbp.trim()) form.dbp = parseFloat(dbp);
    if (alt.trim()) form.alt = parseFloat(alt);
    if (ast.trim()) form.ast = parseFloat(ast);
    if (tc.trim()) form.tc = parseFloat(tc);
    if (tg.trim()) form.tg = parseFloat(tg);
    if (hdl.trim()) form.hdl = parseFloat(hdl);

    try {
      const pred = await evaluateRisk(form, getPatientId());
      setPrediction(pred);
    } catch (err: unknown) {
      if (err instanceof HttpError && err.detail) {
        const d = err.detail as { message?: string; errors?: Record<string, string[]> };
        if (d.errors) {
          const all = Object.values(d.errors).flat();
          setError(all.join('; ') || d.message || 'Dữ liệu không hợp lệ.');
        } else {
          setError(d.message || 'Lỗi khi tính toán.');
        }
      } else {
        setError('Không thể kết nối đến máy chủ hoặc dữ liệu chưa hợp lệ.');
      }
    } finally {
      setLoading(false);
    }
  };

  const riskPct = prediction ? (prediction.value * 100).toFixed(1) : '0';
  const riskNum = prediction ? prediction.value * 100 : 0;
  const riskBand = riskNum < 5 ? 'Thấp' : riskNum < 10 ? 'Trung bình' : 'Cao';
  const riskColor = riskNum < 5 ? 'var(--ok)' : riskNum < 10 ? 'var(--warn)' : 'var(--danger)';

  return (
    <div className="page">
      <p className="eyebrow">Luồng A · Dự phòng & Sàng lọc</p>
      <h1>Đánh giá nguy cơ Đái tháo đường típ 2</h1>
      <p className="lead">
        Dành cho người <strong>chưa được chẩn đoán mắc bệnh</strong>. Hệ thống sử dụng mô hình học máy Survival
        (XGBoost / Cox PH) để ước tính xác suất phát bệnh trong 3–5 năm tới dựa trên chỉ số cơ thể và xét nghiệm.
      </p>

      <div className="grid two" style={{ alignItems: 'flex-start', marginTop: 24 }}>
        <form className="card stack" onSubmit={handleSubmit}>
          <h2>Thông tin đánh giá</h2>

          <div className="form-row" style={{ margin: 0 }}>
            <label className="field" htmlFor={`${formId}-age`}>
              Tuổi
              <input id={`${formId}-age`} type="number" min={18} max={95} value={age} onChange={e => setAge(+e.target.value)} required />
            </label>
            <label className="field" htmlFor={`${formId}-sex`}>
              Giới tính
              <select id={`${formId}-sex`} value={sex} onChange={e => setSex(e.target.value as 'male' | 'female')}>
                <option value="male">Nam</option>
                <option value="female">Nữ</option>
              </select>
            </label>
          </div>

          <div className="form-row" style={{ margin: 0 }}>
            <label className="field" htmlFor={`${formId}-height`}>
              Chiều cao (cm)
              <input id={`${formId}-height`} type="number" min={100} max={220} value={height} onChange={e => setHeight(+e.target.value)} required />
            </label>
            <label className="field" htmlFor={`${formId}-weight`}>
              Cân nặng (kg)
              <input id={`${formId}-weight`} type="number" min={30} max={200} value={weight} onChange={e => setWeight(+e.target.value)} required />
            </label>
            <div className="field">
              BMI (tự tính)
              <div style={{ padding: '8px 10px', fontWeight: 600, color: bmi > 25 ? 'var(--warn)' : 'var(--text)' }}>
                {bmi} kg/m²
              </div>
            </div>
          </div>

          <div className="form-row" style={{ margin: 0 }}>
            <label className="field" htmlFor={`${formId}-fpg`}>
              Đường huyết lúc đói (FPG)
              <input id={`${formId}-fpg`} type="number" step="0.1" value={fpgVal} onChange={e => setFpgVal(+e.target.value)} required />
            </label>
            <label className="field" htmlFor={`${formId}-fpg-unit`}>
              Đơn vị
              <select id={`${formId}-fpg-unit`} value={fpgUnit} onChange={e => setFpgUnit(e.target.value as 'mg/dL' | 'mmol/L')}>
                <option value="mmol/L">mmol/L</option>
                <option value="mg/dL">mg/dL</option>
              </select>
            </label>
            <label className="field" htmlFor={`${formId}-hba1c`}>
              HbA1c (% - tùy chọn)
              <input id={`${formId}-hba1c`} type="number" step="0.1" placeholder="Vd: 5.6" value={hba1c} onChange={e => setHba1c(e.target.value)} />
            </label>
          </div>

          <div className="form-row" style={{ margin: 0 }}>
            <label className="field" htmlFor={`${formId}-sbp`}>
              Huyết áp tâm thu (mmHg)
              <input id={`${formId}-sbp`} type="number" placeholder="120" value={sbp} onChange={e => setSbp(e.target.value)} />
            </label>
            <label className="field" htmlFor={`${formId}-dbp`}>
              Huyết áp tâm trương (mmHg)
              <input id={`${formId}-dbp`} type="number" placeholder="80" value={dbp} onChange={e => setDbp(e.target.value)} />
            </label>
            <label className="field" htmlFor={`${formId}-smoke`}>
              Hút thuốc
              <select id={`${formId}-smoke`} value={smoking} onChange={e => setSmoking(e.target.value as any)}>
                <option value="never">Không bao giờ</option>
                <option value="past">Đã bỏ</option>
                <option value="current">Đang hút</option>
              </select>
            </label>
          </div>

          <label className="check" style={{ marginTop: 8 }}>
            <input type="checkbox" checked={familyHistory} onChange={e => setFamilyHistory(e.target.checked)} />
            <span>Có người thân trực hệ (bố, mẹ, anh chị em) mắc đái tháo đường</span>
          </label>

          <button type="button" className="link small" style={{ textAlign: 'left', alignSelf: 'flex-start' }} onClick={() => setShowAdvanced(!showAdvanced)}>
            {showAdvanced ? '▲ Ẩn chỉ số xét nghiệm nâng cao' : '▼ Nhập thêm mỡ máu & men gan (tùy chọn)'}
          </button>

          {showAdvanced && (
            <div className="stack" style={{ background: 'var(--surface-2)', padding: 12, borderRadius: 10 }}>
              <div className="form-row" style={{ margin: 0 }}>
                <label className="field" htmlFor={`${formId}-alt`}>
                  Men gan ALT (U/L)
                  <input id={`${formId}-alt`} type="number" placeholder="Vd: 25" value={alt} onChange={e => setAlt(e.target.value)} />
                </label>
                <label className="field" htmlFor={`${formId}-ast`}>
                  Men gan AST (U/L)
                  <input id={`${formId}-ast`} type="number" placeholder="Vd: 22" value={ast} onChange={e => setAst(e.target.value)} />
                </label>
              </div>
              <div className="form-row" style={{ margin: 0 }}>
                <label className="field" htmlFor={`${formId}-tc`}>
                  Cholesterol TP (mg/dL)
                  <input id={`${formId}-tc`} type="number" placeholder="Vd: 190" value={tc} onChange={e => setTc(e.target.value)} />
                </label>
                <label className="field" htmlFor={`${formId}-tg`}>
                  Triglyceride (mg/dL)
                  <input id={`${formId}-tg`} type="number" placeholder="Vd: 130" value={tg} onChange={e => setTg(e.target.value)} />
                </label>
                <label className="field" htmlFor={`${formId}-hdl`}>
                  HDL-C (mg/dL)
                  <input id={`${formId}-hdl`} type="number" placeholder="Vd: 50" value={hdl} onChange={e => setHdl(e.target.value)} />
                </label>
              </div>
            </div>
          )}

          {error && <div className="warn">{error}</div>}

          <button type="submit" className="primary" disabled={loading} style={{ marginTop: 12 }}>
            {loading ? 'Đang phân tích mô hình…' : 'Đánh giá nguy cơ'}
          </button>
        </form>

        <div className="stack">
          {prediction ? (
            <div className="card stack">
              <h2>Kết quả đánh giá nguy cơ</h2>
              <div style={{ textAlign: 'center', padding: '16px 0' }}>
                <div style={{ fontSize: 48, fontWeight: 700, color: riskColor }}>
                  {riskPct}%
                </div>
                <div style={{ fontSize: 16, fontWeight: 600, color: riskColor, marginTop: 4 }}>
                  Mức độ nguy cơ: {riskBand}
                </div>
                <p className="small muted" style={{ marginTop: 6 }}>
                  Xác suất ước tính phát triển ĐTĐ típ 2 trong <strong>{prediction.horizon_years} năm tới</strong>.
                </p>
              </div>

              <div style={{ background: 'var(--surface-2)', borderRadius: 8, height: 12, overflow: 'hidden' }}>
                <div style={{ width: `${Math.min(100, riskNum * 4)}%`, height: '100%', background: riskColor, transition: 'width 0.4s ease' }} />
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--muted)' }}>
                <span>Thấp (&lt; 5%)</span>
                <span>Trung bình (5–10%)</span>
                <span>Cao (&gt; 10%)</span>
              </div>

              <div style={{ marginTop: 16, fontSize: 13, lineHeight: 1.6 }} className="muted">
                <div><strong>Mô hình:</strong> {prediction.model === 't2d_risk_3y_cn' ? 'Trung Quốc 3 năm (211k người, XGBoost)' : 'NAGALA Nhật Bản 5 năm (XGBoost)'}</div>
                <div><strong>Độ tin cậy dữ liệu:</strong> {prediction.confidence === 'high' ? 'Cao (nằm trong phân bố dữ liệu huấn luyện)' : 'Trung bình/Thấp'}</div>
                {prediction.warnings && prediction.warnings.length > 0 && (
                  <div style={{ marginTop: 8, color: 'var(--warn)' }}>
                    {prediction.warnings.map((w, i) => <div key={i}>⚠️ {w}</div>)}
                  </div>
                )}
              </div>

              <div className="card" style={{ background: 'var(--bg)', marginTop: 12 }}>
                <h3 style={{ fontSize: 14, margin: '0 0 6px' }}>Khuyến nghị lâm sàng</h3>
                <ul className="small muted" style={{ margin: 0, paddingLeft: 18, lineHeight: 1.6 }}>
                  {riskNum < 5 ? (
                    <>
                      <li>Duy trì chế độ ăn cân đối, giảm đường tinh luyện và nước ngọt có gas.</li>
                      <li>Duy trì hoạt động thể lực ít nhất 150 phút/tuần (đi bộ nhanh, bơi lội, đạp xe).</li>
                      <li>Khám sức khỏe định kỳ và kiểm tra đường huyết mỗi 1–2 năm.</li>
                    </>
                  ) : riskNum < 10 ? (
                    <>
                      <li>Bạn có nguy cơ vừa phải. Nên chú trọng kiểm soát cân nặng và vòng eo.</li>
                      <li>Tăng cường rau xanh, ngũ cốc nguyên hạt; hạn chế đồ ngọt và mỡ động vật.</li>
                      <li>Nên làm xét nghiệm đường huyết đói và HbA1c tại cơ sở y tế hàng năm.</li>
                    </>
                  ) : (
                    <>
                      <li>Nguy cơ cao. Khuyến khích bạn đến cơ sở y tế để bác sĩ tư vấn sàng lọc chi tiết.</li>
                      <li>Xét nghiệm đường huyết lúc đói, nghiệm pháp dung nạp glucose (OGTT) hoặc HbA1c để loại trừ tiền đái tháo đường.</li>
                      <li>Lên kế hoạch can thiệp lối sống sớm (giảm 5–7% cân nặng nếu thừa cân giúp giảm hơn 50% nguy cơ tiến triển thành bệnh).</li>
                    </>
                  )}
                </ul>
              </div>
            </div>
          ) : (
            <div className="card" style={{ textAlign: 'center', padding: '40px 20px' }}>
              <div style={{ fontSize: 36, marginBottom: 12 }}>📊</div>
              <h2>Chưa có kết quả đánh giá</h2>
              <p className="muted small" style={{ maxWidth: 360, margin: '0 auto' }}>
                Điền các chỉ số vào biểu mẫu bên cạnh và nhấn <strong>Đánh giá nguy cơ</strong> để xem xác suất mắc bệnh và phân tích các yếu tố rủi ro.
              </p>
            </div>
          )}
        </div>
      </div>

      {prediction && <ShapChart prediction={prediction} />}

      <p className="disclaimer" style={{ marginTop: 32 }}>
        Công cụ này chỉ mang tính tham khảo dự phòng nguy cơ, không có giá trị chẩn đoán y khoa thay thế bác sĩ chuyên khoa.
      </p>
    </div>
  );
}
