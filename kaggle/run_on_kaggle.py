"""Điểm vào của kernel Kaggle (dạng script): chạy notebook risk_model.ipynb cho từng mô hình bằng nbconvert và lưu
bản đã chạy (.ipynb + .html) vào output.

Kaggle API không trả về notebook kèm output (`kernels pull` chỉ lấy mã nguồn), nên notebook được thực thi bên trong
script này; `python kaggle/push.py fetch` tải về <mô hình>_kaggle_run.ipynb/.html cùng artifact.
"""
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

INPUT = Path('/kaggle/input')
WORK = Path('/kaggle/working')
MODELS = ['t2d_risk_3y_cn', 't2d_risk_5y']


def find_notebook() -> Path:
    for p in INPUT.rglob('risk_model.ipynb'):
        return p
    dest = WORK / 'src'
    if not (dest / 'kaggle/risk_model.ipynb').exists():
        zipfile.ZipFile(next(INPUT.rglob('dcis_code.zip'))).extractall(dest)   # zip chưa được Kaggle giải nén
    return dest / 'kaggle' / 'risk_model.ipynb'


src = find_notebook()
print('Notebook:', src, flush=True)
failed = []
for model in MODELS:
    t0 = time.time()
    name = f'{model}_kaggle_run'
    r = subprocess.run([sys.executable, '-m', 'jupyter', 'nbconvert', '--to', 'notebook', '--execute',
                        '--ExecutePreprocessor.timeout=-1', '--ExecutePreprocessor.kernel_name=python3',
                        '--allow-errors', '--output-dir', str(WORK), '--output', name, str(src)],
                       env={**os.environ, 'DCIS_MODEL': model})
    subprocess.run([sys.executable, '-m', 'jupyter', 'nbconvert', '--to', 'html', '--output-dir', str(WORK),
                    str(WORK / f'{name}.ipynb')])
    # --allow-errors giữ lại notebook dù có ô lỗi (để xem lỗi); đếm ô lỗi để báo trạng thái.
    import nbformat
    out_nb = WORK / f'{name}.ipynb'
    errors = 0
    if out_nb.exists():
        nb = nbformat.read(out_nb, 4)
        errors = sum(o.output_type == 'error' for c in nb.cells if c.cell_type == 'code' for o in c.outputs)
    print(f'{model}: mã thoát {r.returncode}, {errors} ô lỗi, {(time.time() - t0) / 60:.1f} phút', flush=True)
    if r.returncode or errors or not out_nb.exists():
        failed.append(model)
print('Output:', sorted(p.name for p in WORK.iterdir()), flush=True)
if failed:
    sys.exit(f'Lỗi ở: {failed}')
