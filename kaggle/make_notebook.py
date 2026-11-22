"""Sinh kaggle/risk_model.ipynb — notebook chung cho mọi mô hình trong ml/risk/configs.py.

    python kaggle/make_notebook.py

Sửa nội dung notebook ở ĐÂY rồi chạy lại lệnh trên (đừng sửa tay file .ipynb). Mô hình được chọn bằng biến môi
trường DCIS_MODEL (mặc định t2d_risk_3y_cn); kaggle/run_on_kaggle.py chạy notebook lần lượt cho từng mô hình.
"""
from pathlib import Path

import nbformat as nbf

OUT = Path(__file__).with_name('risk_model.ipynb')
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
cells = []

cells.append(md("""# DCIS — Mô hình nguy cơ mắc đái tháo đường típ 2

Notebook **chỉ gọi và trình bày** pipeline trong `ml/risk/` của repo (Bước 2 trong `REBUILD.md`), không chứa code
huấn luyện riêng — kết quả trên Kaggle và trên máy là cùng một quy trình. Mô hình chọn bằng biến môi trường
`DCIS_MODEL`:

| `DCIS_MODEL` | Dữ liệu | Mốc | Ghi chú |
|---|---|---|---|
| `t2d_risk_3y_cn` (mặc định) | Rich Healthcare, Trung Quốc — 211 nghìn người | 3 năm | Không có HbA1c; kiểm định ngoài trên NAGALA |
| `t2d_risk_5y` | NAGALA, Nhật Bản — 15 nghìn người | 5 năm | Có HbA1c; chỉ FPG < 110 mg/dL |

Nội dung: (1) môi trường · (2) kiểm thử · (3) EDA · (4) huấn luyện · (5) kết quả · (6) kiểm định ngoài ·
(7) so với artifact đã commit · (8) thử công cụ `T2DRiskTool` · (9) đóng gói."""))

cells.append(md("## 1. Chuẩn bị môi trường"))
cells.append(code("""import json, os, subprocess, sys, time, warnings, zipfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

warnings.filterwarnings('ignore', category=FutureWarning)
warnings.filterwarnings('ignore', category=DeprecationWarning)
sys.dont_write_bytecode = True            # mã nguồn trên Kaggle nằm ở /kaggle/input (chỉ đọc)

MODEL = os.environ.get('DCIS_MODEL', 't2d_risk_3y_cn')
QUICK = os.environ.get('DCIS_QUICK') == '1'   # lưới nhỏ, bootstrap ít — chỉ để thử notebook
ON_KAGGLE = Path('/kaggle/input').exists()


def find_code_root() -> Path:
    if not ON_KAGGLE:
        for p in [Path.cwd(), *Path.cwd().parents]:
            if (p / 'ml/risk/train.py').exists():
                return p
        raise FileNotFoundError('Hãy mở notebook từ trong repo')
    for p in Path('/kaggle/input').rglob('train.py'):          # Kaggle đã tự giải nén zip
        if p.parent.name == 'risk' and p.parent.parent.name == 'ml':
            return p.parents[2]
    dest = Path('/kaggle/working/src')
    if not (dest / 'ml/risk/train.py').exists():
        z = next(Path('/kaggle/input').rglob('dcis_code.zip'))  # zip còn nguyên → tự giải nén
        zipfile.ZipFile(z).extractall(dest)
    return dest


def find_file(default: Path) -> Path:
    \"\"\"Kaggle: tìm theo tên file trong /kaggle/input; máy: đường dẫn trong repo.\"\"\"
    if ON_KAGGLE:
        return next(Path('/kaggle/input').rglob(default.name))
    return CODE_ROOT / default


CODE_ROOT = find_code_root()
WORK = Path('/kaggle/working') if ON_KAGGLE else CODE_ROOT / 'build/notebook_run'
OUT = WORK / 'artifacts'
sys.path.insert(0, str(CODE_ROOT))

# Ghim phiên bản thư viện để so sánh được kết quả giữa các lần chạy.
PINNED = {'xgboost': '3.4.1', 'lifelines': '0.30.3'}
need = []
for pkg, ver in PINNED.items():
    try:
        if version(pkg) != ver:
            need.append(f'{pkg}=={ver}')
    except PackageNotFoundError:
        need.append(f'{pkg}=={ver}')
if need and ON_KAGGLE:
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', *need])

from ml.risk.configs import CONFIGS

cfg = CONFIGS[MODEL]
DATA = find_file(cfg.default_path)
EXTERNAL = {e.name: find_file(e.default_path) for e in cfg.external}
H = cfg.horizon

build_info = CODE_ROOT / 'BUILD_INFO.json'
print('Mô hình    :', cfg.name, cfg.version, f'(mốc {H:g} năm)', '— CHẠY NHANH' if QUICK else '')
print('Chạy trên  :', 'Kaggle' if ON_KAGGLE else 'máy cục bộ')
print('Mã nguồn   :', CODE_ROOT, json.loads(build_info.read_text()) if build_info.exists() else '(repo)')
print('Dữ liệu    :', DATA, '| kiểm định ngoài:', EXTERNAL or 'không')
print('Python     :', sys.version.split()[0])
for pkg in ['numpy', 'pandas', 'scikit-learn', 'xgboost', 'lifelines', 'matplotlib']:
    print(f'  {pkg:<12}', version(pkg))"""))

cells.append(md("""## 2. Kiểm thử trước khi huấn luyện

Bộ test của `ml/` (chỉ số sống còn tự viết so với lifelines/sklearn, parity TreeSHAP với xgboost) và của
`backend/clinical` (công cụ lâm sàng, `T2DRiskTool`). Môi trường lệch thư viện sẽ lộ ra ở đây."""))
cells.append(code("""r = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--color=no', '-p', 'no:cacheprovider', 'ml/tests',
                    'backend/tests/clinical'], cwd=CODE_ROOT, capture_output=True, text=True,
                   env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
print(r.stdout[-1500:], r.stderr[-1500:])
assert r.returncode == 0, 'Có test lỗi — dừng lại kiểm tra môi trường'"""))

cells.append(md(f"""## 3. Khám phá dữ liệu (EDA)

Bộ đọc dữ liệu (`ml/risk/nagala.py`, `ml/risk/rich_healthcare.py`) làm sạch và ghi lại mọi quyết định trong báo cáo
chất lượng bên dưới (giá trị phi lý → thiếu, cột thiếu quá nhiều → bỏ, quy đổi đơn vị về mg/dL)."""))
cells.append(code("""import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from IPython.display import Image, display

from ml.common import survival_metrics as sm
from ml.risk.features import FEATURES

pd.set_option('display.width', 160)
pd.set_option('display.max_columns', 30)
t0 = time.time()
df, quality = cfg.loader(DATA)
print(f'Đọc dữ liệu: {time.time() - t0:.0f} giây')
print(json.dumps(quality, ensure_ascii=False, indent=1))
print(f"\\nTỷ lệ mắc mới trong thời gian theo dõi: {df.event.mean():.2%} ({df.event.sum()} / {len(df)})")"""))
cells.append(code("""feats = cfg.feature_sets[cfg.variant_preference[0]]
cols = [c for c in feats if c != 'male']
summary = df.groupby('event')[cols].median().T
summary.columns = ['Không mắc (trung vị)', 'Mắc mới (trung vị)']
summary.index = [FEATURES[c][2] + f' ({FEATURES[c][0]})' for c in cols]
display(summary.round(2))
print('Tỷ lệ nam:', f"{df.male.mean():.1%}")"""))

cells.append(md("""### Vì sao phải dùng mô hình sống còn

Thời gian theo dõi không đều. Người có nhãn 0 nhưng mới theo dõi ngắn hơn mốc dự báo **chưa chắc** không mắc — họ
*bị kiểm duyệt*. Coi họ là âm tính thì mô hình học sai; loại bỏ thì mất nhiều dữ liệu và gây lệch."""))
cells.append(code("""rows = []
for t in sorted({3.0, 5.0, H}):
    rows.append({'Mốc (năm)': t,
                 'Mắc trước mốc': int(((df.followup_years <= t) & (df.event == 1)).sum()),
                 'Chắc chắn chưa mắc tại mốc': int((df.followup_years > t).sum()),
                 'Bị kiểm duyệt trước mốc (không biết)': int(((df.followup_years <= t) & (df.event == 0)).sum())})
display(pd.DataFrame(rows).set_index('Mốc (năm)'))

fig, axes = plt.subplots(1, 2, figsize=(12, 4))
axes[0].hist([df.followup_years[df.event == 0], df.followup_years[df.event == 1]], bins=40, stacked=True,
             label=['Không mắc', 'Mắc mới'])
axes[0].axvline(H, c='k', ls='--', lw=1)
axes[0].set(xlabel='Thời gian theo dõi (năm)', ylabel='Số người', title='Thời gian theo dõi')
axes[0].legend()
groups = {'FPG < 100 mg/dL': df.fpg_mgdl < 100, 'FPG 100–109': df.fpg_mgdl.between(100, 110, inclusive='left'),
          'FPG 110–125': df.fpg_mgdl >= 110}
if 'hba1c_pct' in df:
    groups['HbA1c 5,7–6,4%'] = df.hba1c_pct >= 5.7
for name, mask in groups.items():
    if mask.sum() < 50:
        continue
    km = sm.kaplan_meier(df.followup_years[mask], df.event[mask])
    axes[1].step(np.r_[0, km.times], 1 - np.r_[1, km.surv], where='post', label=f'{name} (n={mask.sum()})')
axes[1].axvline(H, c='k', ls='--', lw=1)
axes[1].set(xlabel='Năm', ylabel='Tỷ lệ mắc tích luỹ (1 − KM)', title='Kaplan–Meier theo nhóm đường huyết')
axes[1].legend()
plt.tight_layout()
plt.show()"""))
cells.append(code("""show = [c for c in ['hba1c_pct', 'fpg_mgdl', 'bmi', 'age', 'tg_mgdl'] if c in df][:4]
fig, axes = plt.subplots(1, len(show), figsize=(4 * len(show), 3.5))
for ax, c in zip(np.atleast_1d(axes), show):
    ax.boxplot([df.loc[df.event == 0, c], df.loc[df.event == 1, c]], showfliers=False)
    ax.set_xticks([1, 2], ['Không mắc', 'Mắc mới'])
    ax.set_title(f'{FEATURES[c][2]} ({FEATURES[c][0]})')
plt.tight_layout()
plt.show()
if 'site' in df:
    by_site = df.groupby('site').agg(n=('event', 'size'), ty_le_mac=('event', 'mean'))
    print('Theo điểm khám (cỡ mẫu và tỷ lệ mắc khác nhau giữa các điểm):')
    display(by_site.sort_values('n', ascending=False).round(3).T)
print('Miền đầu vào:', {c: (round(df[c].min(), 1), round(df[c].max(), 1)) for c in ['age', 'fpg_mgdl', 'bmi']},
      '→ ngoài miền này công cụ từ chối, không ngoại suy.')"""))

cells.append(md("""## 4. Huấn luyện

`ml.risk.train.run`: chia 80/20 theo người → CV 5-fold chọn siêu tham số cho Cox PH và XGBoost `survival:cox`
(tiêu chí IPA) → huấn luyện lại trên train → đánh giá một lần trên test (bootstrap) → kiểm định ngoài (nếu có) →
xuất artifact. Với bộ Trung Quốc bước này mất vài chục phút."""))
cells.append(code("""from ml.risk.train import run

t0 = time.time()
metrics = run(cfg, DATA, OUT, quick=QUICK, external_paths=EXTERNAL)
print(f'Xong sau {(time.time() - t0) / 60:.1f} phút → {OUT / cfg.name / cfg.version}')"""))

cells.append(md("## 5. Kết quả trên tập test"))
cells.append(code("""def fmt_ci(t, k):
    lo, hi = t['ci95'].get(k, [np.nan, np.nan])
    return f"{t[k]:.3f} ({lo:.3f}–{hi:.3f})"

rows = []
for v, d in metrics['variants'].items():
    for fam, t in d['test'].items():
        rows.append({'Biến thể': v, 'Mô hình': fam + (' ✓' if fam == d['selected_family'] else ''),
                     'C-index': fmt_ci(t, 'c_index'), f'AUC({H:g} năm)': fmt_ci(t, 'auc_t'),
                     'Brier': f"{t['brier_t']:.4f}", 'IPA': fmt_ci(t, 'ipa_t'), 'E/O': fmt_ci(t, 'e_o_ratio')})
print('Chia tập:', metrics['split'], '\\n✓ = họ mô hình được chọn theo CV (không theo test)')
pd.DataFrame(rows)"""))
cells.append(code("""cv_rows = []
for v, d in metrics['variants'].items():
    for t in d['cv']['cox']['trials']:
        cv_rows.append({'Biến thể': v, 'Mô hình': f"Cox pen={t['penalizer']}", 'C-index': t['c_index'],
                        'IPA': t['ipa_t'], 'E/O': t['e_o_ratio']})
    for t in d['cv']['xgb']['trials']:
        p = t['params']
        cv_rows.append({'Biến thể': v, 'Mô hình': f"XGB d={p['max_depth']} mcw={p['min_child_weight']} "
                        f"λ={p['reg_lambda']} r={t['rounds']}", 'C-index': t['c_index'], 'IPA': t['ipa_t'],
                        'E/O': t['e_o_ratio']})
print('CV out-of-fold trên train — C-index thường gần bằng nhau, IPA mới phân biệt được mô hình nén xác suất')
pd.DataFrame(cv_rows).round(3)"""))
cells.append(code("""display(Image(filename=str(OUT / cfg.name / cfg.version / 'calibration.png')))
for v, d in metrics['variants'].items():
    print(f'— {v}: nhóm con trên test')
    display(pd.DataFrame(d['test_subgroups']).round(3))"""))
cells.append(code("""full = cfg.variant_preference[0]
hr = pd.DataFrame(metrics['variants'][full]['cox']['hazard_ratios'])
hr['ph_test_p'] = hr.feature.map(metrics['variants'][full]['cox'].get('ph_test_p', {}))
print(f'Hazard ratio của Cox (biến thể {full}) — trên thang đã biến đổi (log với TG, men gan; log1p với rượu).')
print('ph_test_p < 0,01: vi phạm giả định hazard tỷ lệ (Schoenfeld).')
hr.round(3)"""))
cells.append(code("""for v, d in metrics['variants'].items():
    imp = pd.DataFrame(d['importance_test']).set_index('label')['mean_abs_contribution']
    imp.sort_values().plot.barh(figsize=(6, 0.35 * len(imp) + 1), title=f'{v} — mức quan trọng (TB |đóng góp log-hazard|)')
    plt.show()
lr = {v: d['logistic_fixed_horizon'] for v, d in metrics['variants'].items()}
print(f'So sánh phụ — Logistic Regression mốc {H:g} năm (bỏ người bị kiểm duyệt):')
pd.DataFrame({v: {'LR AUROC': c['logistic']['auroc'], 'LR AUPRC': c['logistic']['auprc'],
                  'Survival AUROC (cùng tập)': c['selected_survival_same_subset']['auroc'],
                  'Survival AUPRC (cùng tập)': c['selected_survival_same_subset']['auprc'],
                  'Bị loại khỏi train': c['train_excluded_censored']} for v, c in lr.items()}).round(3)"""))

cells.append(md("""## 6. Kiểm định ngoài

Áp **nguyên** mô hình đã huấn luyện (không chỉnh gì) lên một bộ dữ liệu khác quốc gia, chỉ trên người nằm trong miền
huấn luyện. Phân biệt (C-index, AUC) thường giữ được; hiệu chỉnh (E/O, IPA) thường giảm vì tỷ lệ mắc nền khác nhau."""))
cells.append(code("""ext_rows = []
for v, d in metrics['variants'].items():
    for name, x in d['external_validation'].items():
        if 'c_index' not in x:
            print(v, name, x.get('skipped'))
            continue
        ext_rows.append({'Biến thể': v, 'Bộ dữ liệu': name, 'Số người (trong miền)': x['rows_in_domain'],
                         'Ca mắc trước mốc': x['events_by_t'], 'C-index': fmt_ci(x, 'c_index'),
                         f'AUC({H:g} năm)': fmt_ci(x, 'auc_t'), 'IPA': fmt_ci(x, 'ipa_t'), 'E/O': fmt_ci(x, 'e_o_ratio')})
        print(f'— {v} trên {name}: nhóm con')
        display(pd.DataFrame(x['subgroups']).round(3))
display(pd.DataFrame(ext_rows)) if ext_rows else print('Mô hình này không có bộ kiểm định ngoài.')"""))

cells.append(md("""## 7. So với artifact đã commit trong repo

Cùng seed, cùng code, khác máy/hệ điều hành. Cox tất định; XGBoost có thể lệch nhẹ giữa CPU ARM (Mac) và x86
(Kaggle) do khác biệt số thực, khiến lựa chọn siêu tham số gần hoà có thể đổi."""))
cells.append(code("""from backend.clinical.predictive import PredictionError
from backend.clinical.predictive.risk import T2DRiskTool

ref_dir = CODE_ROOT / 'artifacts' / cfg.name / cfg.version
new_dir = OUT / cfg.name / cfg.version
new_tool = T2DRiskTool.load(new_dir / 'model.json')
if not (ref_dir / 'metrics.json').exists():
    print('Repo chưa có artifact', cfg.name, cfg.version, '— bỏ qua so sánh.')
else:
    ref_metrics = json.loads((ref_dir / 'metrics.json').read_text())
    cmp = []
    for v, d in metrics['variants'].items():
        r = ref_metrics['variants'][v]
        for k in ['c_index', 'auc_t', 'brier_t', 'ipa_t', 'e_o_ratio']:
            cmp.append({'Biến thể': v, 'Chỉ số': k, 'Repo': r['test'][r['selected_family']][k],
                        'Lần chạy này': d['test'][d['selected_family']][k]})
    cmp = pd.DataFrame(cmp)
    cmp['Chênh'] = cmp['Lần chạy này'] - cmp['Repo']
    print('Họ được chọn — repo:', {v: r['selected_family'] for v, r in ref_metrics['variants'].items()},
          '| lần này:', {v: d['selected_family'] for v, d in metrics['variants'].items()})
    display(cmp.round(5))
    ref_tool = T2DRiskTool.load(ref_dir / 'model.json')
    sample = df.sample(500, random_state=0)
    diffs = {}
    for variant in cfg.feature_sets:
        names = cfg.feature_sets[variant]
        d = []
        for _, row in sample.iterrows():
            inputs = {n: float(row[n]) for n in names}
            try:
                d.append(abs(ref_tool.predict(inputs).value - new_tool.predict(inputs).value))
            except PredictionError:   # giá trị ngoài miền train → công cụ từ chối, bỏ qua
                pass
        diffs[variant] = {'n': len(d), 'max': max(d), 'mean': float(np.mean(d))}
    print('Chênh lệch xác suất dự đoán giữa hai artifact:', diffs)"""))

cells.append(md("""## 8. Thử công cụ mà agent sẽ gọi

`T2DRiskTool` nạp `model.json` vừa tạo. Đơn vị bắt buộc; người đã mắc, chỉ số ở ngưỡng chẩn đoán hoặc ngoài miền
huấn luyện bị từ chối kèm lý do. Công cụ chỉ dùng những biến mô hình cần; biến thừa bị bỏ qua."""))
cells.append(code("""from backend.clinical.state import PatientContext

no_dm = PatientContext(diabetes_status='no_diabetes', status_source='self_reported')
labs = {'sbp': 128, 'dbp': 82, 'tc': {'value': 5.2, 'unit': 'mmol/L'}, 'tg': {'value': 1.8, 'unit': 'mmol/L'},
        'alt': 30}
cases = {
    'Nam 45 tuổi, BMI 27, FPG 5,9 mmol/L, HbA1c 5,9%': (
        {'age': 45, 'sex': 'male', 'bmi': 27, 'fpg': {'value': 5.9, 'unit': 'mmol/L'},
         'hba1c': {'value': 5.9, 'unit': '%'}}, no_dm),
    'Như trên + huyết áp, mỡ máu, ALT': (
        {'age': 45, 'sex': 'male', 'bmi': 27, 'fpg': {'value': 5.9, 'unit': 'mmol/L'},
         'hba1c': {'value': 5.9, 'unit': '%'}, **labs}, no_dm),
    'Nữ 30 tuổi, BMI 21, FPG 88 mg/dL, HbA1c 5,2%': (
        {'age': 30, 'sex': 'female', 'bmi': 21, 'fpg': {'value': 88, 'unit': 'mg/dL'},
         'hba1c': {'value': 5.2, 'unit': '%'}}, no_dm),
    'FPG 118 mg/dL (tiền ĐTĐ, ngoài miền NAGALA)': (
        {'age': 50, 'sex': 'male', 'bmi': 26, 'fpg': {'value': 118, 'unit': 'mg/dL'},
         'hba1c': {'value': 6.0, 'unit': '%'}}, no_dm),
    'HbA1c 6,7% (ngưỡng chẩn đoán)': (
        {'age': 50, 'sex': 'male', 'bmi': 27, 'fpg': {'value': 105, 'unit': 'mg/dL'},
         'hba1c': {'value': 6.7, 'unit': '%'}}, no_dm),
    'Thiếu đơn vị đường huyết': ({'age': 50, 'sex': 'male', 'bmi': 27, 'fpg': 105,
                                  'hba1c': {'value': 5.8, 'unit': '%'}}, no_dm),
    'Người đã mắc ĐTĐ típ 2': ({'age': 50, 'sex': 'male', 'bmi': 27, 'fpg': {'value': 105, 'unit': 'mg/dL'},
                               'hba1c': {'value': 5.8, 'unit': '%'}},
                              PatientContext(diabetes_status='type2', status_source='confirmed')),
}
for title, (inputs, ctx) in cases.items():
    print('■', title)
    try:
        p = new_tool.predict(inputs, ctx)
        ci = f" (KTC 95% {p.interval[0]:.1%}–{p.interval[1]:.1%})" if p.interval else ''
        print(f'  Nguy cơ {p.horizon_years:g} năm: {p.value:.1%}{ci} · biến thể {p.variant} · độ tin cậy {p.confidence}')
        for e in p.explanations:
            val = ('có' if e.value else 'không') if e.unit == '0/1' else f'{e.value:.4g} {e.unit}'
            print(f'    {"↑" if e.direction == "increase" else "↓"} {e.label}: {val} (log-hazard {e.contribution:+.2f})')
        for w in p.warnings:
            print('  ⚠', w)
    except PredictionError as exc:
        for e in exc.errors:
            print('  ✗', e)"""))

cells.append(md("## 9. Đóng gói kết quả để tải về"))
cells.append(code("""bundle = WORK / f'{cfg.name}_{cfg.version}_artifacts.zip'
with zipfile.ZipFile(bundle, 'w', zipfile.ZIP_DEFLATED) as z:
    for p in sorted(new_dir.iterdir()):
        z.write(p, f'{cfg.name}/{cfg.version}/{p.name}')
print(bundle, f'{bundle.stat().st_size / 1024:.0f} KB')
card = json.loads((new_dir / 'model_card.json').read_text())
print(json.dumps(card['headline_metrics'], ensure_ascii=False, indent=1)[:1500])"""))

nb = nbf.v4.new_notebook(cells=cells)
nb.metadata['kernelspec'] = {'name': 'python3', 'display_name': 'Python 3', 'language': 'python'}
nb.metadata['language_info'] = {'name': 'python'}
nbf.write(nb, OUT)
print('Đã ghi', OUT, len(cells), 'ô')
