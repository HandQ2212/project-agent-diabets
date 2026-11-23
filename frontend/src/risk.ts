import { HttpError, readDetail } from './api';

export type Explanation = {
  feature: string;
  label: string;
  value: number;
  unit: string;
  contribution: number;
  direction: 'increase' | 'decrease';
};

export type RiskPrediction = {
  value: number;
  confidence: 'low' | 'medium' | 'high';
  interval?: [number, number] | null;
  horizon_years: number;
  model: string;
  version: string;
  variant: string;
  explanations: Explanation[];
  warnings: string[];
  intended_use: string;
};

export type RiskInputForm = {
  age: number;
  sex: 'male' | 'female';
  height_cm?: number;
  weight_kg?: number;
  bmi?: number;
  fpg_value: number;
  fpg_unit: 'mg/dL' | 'mmol/L';
  hba1c_value?: number;
  sbp?: number;
  dbp?: number;
  smoking?: 'never' | 'past' | 'current';
  family_history?: boolean;
  alt?: number;
  ast?: number;
  tc?: number;
  tg?: number;
  hdl?: number;
};

export async function evaluateRisk(form: RiskInputForm, patientId?: string | null): Promise<RiskPrediction> {
  const inputs: Record<string, unknown> = {
    age: form.age,
    sex: form.sex,
    fpg: { value: form.fpg_value, unit: form.fpg_unit },
  };
  if (form.height_cm && form.weight_kg) {
    inputs.height_cm = form.height_cm;
    inputs.weight_kg = form.weight_kg;
  } else if (form.bmi) {
    inputs.bmi = form.bmi;
  }
  if (form.hba1c_value) {
    inputs.hba1c = { value: form.hba1c_value, unit: '%' };
  }
  if (form.sbp) inputs.sbp = form.sbp;
  if (form.dbp) inputs.dbp = form.dbp;
  if (form.smoking) inputs.smoking = form.smoking;
  if (form.family_history !== undefined) inputs.family_history_diabetes = form.family_history ? 1 : 0;
  if (form.alt) inputs.alt = form.alt;
  if (form.ast) inputs.ast = form.ast;
  if (form.tc) inputs.tc_mgdl = form.tc;
  if (form.tg) inputs.tg_mgdl = form.tg;
  if (form.hdl) inputs.hdl_mgdl = form.hdl;

  const r = await fetch('/api/risk/evaluate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ inputs, patient_id: patientId || undefined }),
  });
  if (!r.ok) {
    const detail = await readDetail(r);
    throw new HttpError(r.status, detail);
  }
  return r.json() as Promise<RiskPrediction>;
}
