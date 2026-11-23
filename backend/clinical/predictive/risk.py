"""Công cụ nguy cơ mắc ĐTĐ típ 2 (luồng A) — nạp artifact do `python -m ml.risk.train --model <tên>` tạo.

Hai mô hình (artifacts/<tên>/<phiên bản>/model.json):
  t2d_risk_3y_cn  nguy cơ 3 năm, cohort Trung Quốc 211 nghìn người, FPG đến 125 mg/dL, không dùng HbA1c (mặc định)
  t2d_risk_5y     nguy cơ 5 năm, NAGALA (Nhật), dùng HbA1c, chỉ FPG < 110 mg/dL
`pick_risk_tool` chọn mô hình theo đầu vào: có HbA1c → ưu tiên t2d_risk_5y; không thì t2d_risk_3y_cn; mô hình ưu tiên
không chạy được (vd. FPG ngoài miền) thì thử mô hình còn lại.

Đầu vào là dict. Chỉ số xét nghiệm phải có đơn vị — KHÔNG đoán:
    {'age': 45, 'sex': 'male', 'bmi': 29,
     'fpg': {'value': 5.9, 'unit': 'mmol/L'}, 'hba1c': {'value': 5.9, 'unit': '%'}}
Hoặc dùng thẳng tên biến chuẩn kèm đơn vị trong tên: `fpg_mgdl`, `hba1c_pct`, `tg_mgdl`...
BMI có thể thay bằng `weight_kg` + `height_cm`. Thêm vòng eo, huyết áp, mỡ máu, men gan... → biến thể `full`.

Luật an toàn trước khi chạy mô hình:
  - Trạng thái bệnh phải thuộc `eligible_statuses` (không chạy cho người đã mắc), không mang thai.
  - Chỉ số ở ngưỡng chẩn đoán (FPG ≥ 126 mg/dL hoặc HbA1c ≥ 6,5%) → không ước tính, khuyên xét nghiệm xác nhận.
  - Ngoài miền huấn luyện [min, max] → từ chối; ngoài [p1, p99] → độ tin cậy thấp.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from functools import lru_cache
from pathlib import Path

from backend.clinical.predictive.base import Explanation, Prediction, PredictionError
from backend.clinical.predictive.trees import TreeEnsemble
from backend.clinical.state import PatientContext
from backend.clinical.tools import units
from backend.clinical.tools.glycemia import screening_category

RISK_MODELS: dict[str, str] = {'t2d_risk_3y_cn': '1.0.0', 't2d_risk_5y': '1.0.0'}   # tên → phiên bản đang dùng
DEFAULT_MODEL = 't2d_risk_5y'
REPO_ROOT = Path(__file__).resolve().parents[3]
Z95 = 1.959964


def artifacts_dir() -> Path:
    return Path(os.environ.get('DCIS_ARTIFACTS_DIR', REPO_ROOT / 'artifacts'))


def _norm_unit(raw) -> str | None:
    if not isinstance(raw, str):
        return None
    s = raw.replace(' ', '').lower()
    if s in {'%', 'percent', 'phầntrăm'}:
        return '%'
    if s in {'mmol/mol', 'mmolmol'}:
        return 'mmol/mol'
    return units.normalize_glucose_unit(raw)   # 'mg/dL' | 'mmol/L' | None (dùng chung cho mỡ máu)


# khóa chung → (biến chuẩn, nhãn, {đơn vị: hàm quy đổi về đơn vị chuẩn})
_MEASURES = {
    'fpg': ('fpg_mgdl', 'Đường huyết lúc đói', {'mg/dL': lambda v: v, 'mmol/L': units.mmoll_to_mgdl}),
    'hba1c': ('hba1c_pct', 'HbA1c', {'%': lambda v: v, 'mmol/mol': units.hba1c_mmolmol_to_percent}),
    'tg': ('tg_mgdl', 'Triglycerid', {'mg/dL': lambda v: v, 'mmol/L': lambda v: v * units.MGDL_PER_MMOLL_TG}),
    'hdl': ('hdl_mgdl', 'HDL-cholesterol', {'mg/dL': lambda v: v, 'mmol/L': lambda v: v * units.MGDL_PER_MMOLL_CHOL}),
    'tc': ('tc_mgdl', 'Cholesterol toàn phần',
           {'mg/dL': lambda v: v, 'mmol/L': lambda v: v * units.MGDL_PER_MMOLL_CHOL}),
}
_NUMERIC = {'age', 'bmi', 'waist_cm', 'sbp', 'dbp', 'alt', 'ast', 'ggt', 'ethanol_g_wk', 'weight_kg', 'height_cm',
            'fpg_mgdl', 'hba1c_pct', 'tg_mgdl', 'hdl_mgdl', 'tc_mgdl'}
_BINARY = {'male', 'fatty_liver', 'exercise', 'smoking_current', 'smoking_past'}
_SMOKING = {'never': (0, 0), 'past': (0, 1), 'current': (1, 0)}
_TRANSFORMS = {'identity': lambda v: v, 'log': math.log, 'log1p': math.log1p}


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def normalize_inputs(inputs: dict) -> tuple[dict[str, float], list[str]]:
    """Quy đổi đầu vào về biến chuẩn của mô hình. Trả (giá trị, lỗi); khóa lạ bị bỏ qua."""
    out: dict[str, float] = {}
    errors: list[str] = []
    for key, raw in inputs.items():
        if raw is None:
            continue
        if key in _MEASURES:
            canon, label, conv = _MEASURES[key]
            if not isinstance(raw, dict) or not _is_number(raw.get('value')):
                errors.append(f'{label}: cần giá trị số kèm đơn vị, vd. {{"value": 5.9, "unit": "mmol/L"}}')
                continue
            unit = _norm_unit(raw.get('unit'))
            if unit is None:
                errors.append(f'{label}: thiếu hoặc không nhận ra đơn vị ({raw.get("unit")!r}) — cần hỏi lại người dùng')
                continue
            if unit not in conv:
                errors.append(f'{label}: đơn vị {unit} không dùng cho chỉ số này')
                continue
            out[canon] = float(conv[unit](float(raw['value'])))
        elif key == 'sex':
            if raw not in ('male', 'female'):
                errors.append("Giới tính phải là 'male' hoặc 'female'")
            else:
                out['male'] = 1.0 if raw == 'male' else 0.0
        elif key == 'smoking':
            if raw not in _SMOKING:
                errors.append("Hút thuốc phải là 'never', 'past' hoặc 'current'")
            else:
                out['smoking_current'], out['smoking_past'] = map(float, _SMOKING[raw])
        elif key in _BINARY:
            if raw not in (0, 1, True, False):
                errors.append(f'{key}: phải là 0/1 hoặc true/false')
            else:
                out[key] = float(bool(raw))
        elif key in _NUMERIC:
            if not _is_number(raw):
                errors.append(f'{key}: phải là số')
            else:
                out[key] = float(raw)
    if 'bmi' not in out and 'weight_kg' in out and 'height_cm' in out and out['height_cm'] > 0:
        out['bmi'] = out['weight_kg'] / (out['height_cm'] / 100) ** 2
    out.pop('weight_kg', None)
    out.pop('height_cm', None)
    return out, errors


class T2DRiskTool:
    def __init__(self, spec: dict):
        self.spec = spec
        self.name: str = spec['name']
        self.population_warning: str = spec.get('population_warning', 'Mô hình chưa được kiểm định trên người Việt Nam')
        self.version: str = spec['version']
        self.intended_use: str = spec['intended_use']
        self.horizon: float = spec['horizon_years']
        self.eligible_statuses = frozenset(spec['eligible_statuses'])
        self.preference: list[str] = spec['variant_preference']
        self.variants: dict = spec['variants']
        self._ensembles = {v: TreeEnsemble(s['model']['trees'], s['model']['base_margin'])
                           for v, s in self.variants.items() if s['model']['kind'] == 'xgb_cox'}

    @classmethod
    def load(cls, path: Path | None = None, name: str = DEFAULT_MODEL) -> 'T2DRiskTool':
        path = path or artifacts_dir() / name / RISK_MODELS[name] / 'model.json'
        return cls(json.loads(Path(path).read_text(encoding='utf-8')))

    # ---- điều kiện áp dụng ---------------------------------------------------------------------------------
    def check_eligibility(self, context: PatientContext) -> list[str]:
        errors = []
        if context.diabetes_status not in self.eligible_statuses:
            errors.append('Mô hình nguy cơ chỉ dành cho người CHƯA được chẩn đoán đái tháo đường '
                          f'(trạng thái hiện tại: {context.diabetes_status})')
        if context.pregnant:
            errors.append('Không áp dụng cho phụ nữ đang mang thai')
        return errors

    def _features(self, variant: str) -> list[dict]:
        return self.variants[variant]['features']

    def missing_inputs(self, inputs: dict) -> list[str]:
        """Biến còn thiếu cho biến thể tối thiểu (cuối danh sách ưu tiên)."""
        values, _ = normalize_inputs(inputs)
        return [f['name'] for f in self._features(self.preference[-1]) if f['name'] not in values]

    def _resolve(self, inputs: dict) -> tuple[str | None, dict[str, float], list[str]]:
        values, errors = normalize_inputs(inputs)
        if errors:
            return None, values, errors
        # Ở ngưỡng chẩn đoán → không phải câu hỏi "nguy cơ" nữa (HANDOFF §3).
        diag = []
        if 'fpg_mgdl' in values and screening_category('fpg', values['fpg_mgdl']) == 'diabetes_range':
            diag.append(f'Đường huyết lúc đói {values["fpg_mgdl"]:.0f} mg/dL ở ngưỡng chẩn đoán đái tháo đường (≥ 126)')
        if 'hba1c_pct' in values and screening_category('hba1c', values['hba1c_pct']) == 'diabetes_range':
            diag.append(f'HbA1c {values["hba1c_pct"]:.1f}% ở ngưỡng chẩn đoán đái tháo đường (≥ 6,5%)')
        if diag:
            return None, values, [*diag, 'Không ước tính nguy cơ: cần xét nghiệm xác nhận và gặp bác sĩ']

        ood: list[str] = []
        for variant in self.preference:
            feats = self._features(variant)
            if any(f['name'] not in values for f in feats):
                continue
            bad = [f"{f['label']} = {values[f['name']]:g} {f['unit']} nằm ngoài miền dữ liệu huấn luyện "
                   f"[{f['domain']['min']:g}; {f['domain']['max']:g}]"
                   for f in feats if not f['domain']['min'] <= values[f['name']] <= f['domain']['max']]
            if not bad:
                return variant, values, []
            ood += [b for b in bad if b not in ood]
        if ood:
            return None, values, ood
        labels = {f['name']: f['label'] for f in self._features(self.preference[-1])}
        missing = [labels[n] for n in self.missing_inputs(inputs)]
        return None, values, [f'Thiếu thông tin: {", ".join(missing)}']

    def validate(self, inputs: dict) -> list[str]:
        return self._resolve(inputs)[2]

    # ---- dự đoán ---------------------------------------------------------------------------------------------
    def predict(self, inputs: dict, context: PatientContext | None = None) -> Prediction:
        variant, values, errors = self._resolve(inputs)
        if context is not None:
            errors = self.check_eligibility(context) + errors
        if errors or variant is None:
            raise PredictionError(errors)

        spec = self.variants[variant]
        feats = spec['features']
        model = spec['model']
        x = [_TRANSFORMS[f['transform']](values[f['name']]) for f in feats]

        interval = None
        if model['kind'] == 'cox_linear':
            names = [f['name'] for f in feats]
            d = [xi - model['means'][n] for xi, n in zip(x, names)]
            contrib = [model['coefficients'][n] * di for n, di in zip(names, d)]
            lp = sum(contrib)
            cov = model['covariance']
            se = math.sqrt(max(0.0, sum(d[i] * cov[i][j] * d[j] for i in range(len(d)) for j in range(len(d)))))
            interval = (self._risk(model, lp - Z95 * se), self._risk(model, lp + Z95 * se))
        elif model['kind'] == 'xgb_cox':
            ens = self._ensembles[variant]
            contrib, bias = ens.contributions(x, len(x))
            lp = bias + sum(contrib)
        else:  # pragma: no cover - artifact hỏng
            raise PredictionError([f'Loại mô hình không hỗ trợ: {model["kind"]}'])

        warnings: list[str] = []
        tails = [f['label'] for f in feats
                 if not f['domain']['p01'] <= values[f['name']] <= f['domain']['p99']]
        if tails:
            confidence = 'low'
            warnings.append(f'Giá trị hiếm gặp trong dữ liệu huấn luyện: {", ".join(tails)} — ước tính kém chắc chắn')
        else:
            confidence = 'high' if variant == 'full' else 'medium'
        if variant != self.preference[0]:
            extra = [f['label'] for f in self._features(self.preference[0]) if f['name'] not in values]
            warnings.append(f'Chỉ dùng các chỉ số cơ bản; thêm {", ".join(extra)} sẽ ước tính đầy đủ hơn')
        if context is not None and context.diabetes_status == 'unknown':
            warnings.append('Chưa xác nhận người dùng chưa mắc đái tháo đường — kết quả chỉ có nghĩa nếu chưa mắc')
        warnings.append(self.population_warning)

        explanations = sorted(
            (Explanation(feature=f['name'], label=f['label'], value=values[f['name']], unit=f['unit'],
                         contribution=c, direction='increase' if c > 0 else 'decrease')
             for f, c in zip(feats, contrib) if abs(c) >= 1e-3),
            key=lambda e: -abs(e.contribution))[:5]
        used = {f['name']: round(values[f['name']], 4) for f in feats}
        return Prediction(
            value=self._risk(model, lp, values), interval=interval, confidence=confidence, explanations=explanations,
            model=self.name, version=self.version, variant=variant, horizon_years=self.horizon,
            intended_use=self.intended_use,
            warnings=warnings, inputs_used=used,
            inputs_hash=hashlib.sha256(json.dumps(used, sort_keys=True).encode()).hexdigest()[:16])

    @staticmethod
    def _risk(model: dict, lp: float, values: dict | None = None) -> float:
        r = 1.0 - math.exp(-model['cumhaz0_at_horizon'] * math.exp(lp))
        if values and 'subgroup_calibration' in model:
            cal = model['subgroup_calibration']
            fpg = values.get('fpg_mgdl')
            if fpg is not None and 110.0 <= fpg <= 125.0:
                scale = cal.get('fpg_110_125_scale', 1.0)
                r = min(1.0, r * scale)
        return r


@lru_cache(maxsize=None)
def get_risk_tool(name: str = DEFAULT_MODEL) -> T2DRiskTool:
    return T2DRiskTool.load(name=name)


def pick_risk_tool(inputs: dict, context: PatientContext | None = None) -> tuple[T2DRiskTool | None, dict[str, list[str]]]:
    """Chọn mô hình chạy được cho đầu vào này. Trả (công cụ hoặc None, lỗi của từng mô hình đã thử).

    Có HbA1c → thử t2d_risk_5y trước (HbA1c là yếu tố mạnh nhất); không → t2d_risk_3y_cn (dữ liệu lớn hơn, châu Á,
    phủ FPG đến 125 mg/dL). Lỗi chung (ngưỡng chẩn đoán, sai nhóm bệnh nhân, thiếu đơn vị) khiến cả hai đều từ chối.
    """
    has_hba1c = inputs.get('hba1c') is not None or inputs.get('hba1c_pct') is not None
    order = ['t2d_risk_5y', 't2d_risk_3y_cn'] if has_hba1c else ['t2d_risk_3y_cn', 't2d_risk_5y']
    errors: dict[str, list[str]] = {}
    for name in order:
        tool = get_risk_tool(name)
        errs = (tool.check_eligibility(context) if context is not None else []) + tool.validate(inputs)
        if not errs:
            return tool, errors
        errors[name] = errs
    return None, errors
