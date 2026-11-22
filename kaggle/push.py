"""Đóng gói và đẩy phần huấn luyện lên Kaggle (dataset riêng tư + notebook riêng tư), rồi tải kết quả về.

    python kaggle/push.py build            # chỉ đóng gói vào build/kaggle/ (xem trước, không gửi gì)
    python kaggle/push.py push             # đóng gói + tạo/cập nhật 2 dataset + đẩy notebook (Kaggle tự chạy)
    python kaggle/push.py status           # trạng thái lần chạy gần nhất
    python kaggle/push.py fetch            # tải notebook đã chạy + artifact về build/kaggle/output/

Cần Kaggle CLI (`pip install kaggle`) và token trong ~/.kaggle. Được đẩy lên, đều riêng tư:
  <user>/dcis-ml-code            mã nguồn ml/ + backend/clinical/ + kaggle/ + test + artifact (zip, kèm BUILD_INFO.json)
  <user>/nagala-cohort           data/raw/nagala/nagala.xlsx                     (chỉ tạo lần đầu)
  <user>/rich-healthcare-cohort  data/raw/rich_healthcare/rc_health_care_20180820.xlsx (chỉ tạo lần đầu)
  <user>/dcis-risk-models        kernel script kaggle/run_on_kaggle.py: chạy kaggle/risk_model.ipynb cho từng mô hình
Notebook chỉ GỌI code trong ml/ (không chép code) để kết quả trên Kaggle và trên máy là cùng một pipeline.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build' / 'kaggle'
RUNNER = ROOT / 'kaggle' / 'run_on_kaggle.py'

CODE_SLUG = 'dcis-ml-code'
KERNEL_SLUG = 'dcis-risk-models'
# slug → (file dữ liệu, tiêu đề, phụ đề, giấy phép)
DATASETS = {
    'nagala-cohort': (ROOT / 'data/raw/nagala/nagala.xlsx', 'NAGALA cohort',
                      'NAfld in the Gifu Area, Longitudinal Analysis — bản sao riêng tư để huấn luyện', 'unknown'),
    'rich-healthcare-cohort': (ROOT / 'data/raw/rich_healthcare/rc_health_care_20180820.xlsx',
                               'Rich Healthcare China cohort',
                               'Chen 2018 BMJ Open, Dryad doi:10.5061/dryad.ft8750v — bản sao riêng tư', 'CC0-1.0'),
}

# Chỉ lấy file Git đang theo dõi trong các thư mục này (không lấy dữ liệu thô, cache, .env...).
CODE_PATHS = ['ml', 'kaggle', 'eval', 'backend/__init__.py', 'backend/clinical', 'backend/tests/__init__.py',
              'backend/tests/clinical', 'artifacts/t2d_risk_5y', 'artifacts/t2d_risk_3y_cn', 'requirements.txt',
              'requirements-ml.txt']


def kaggle_bin() -> str:
    exe = Path(sys.executable).with_name('kaggle')
    return str(exe) if exe.exists() else 'kaggle'


def kaggle(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run([kaggle_bin(), *args], cwd=ROOT, text=True, capture_output=True, check=check)


def kaggle_user() -> str:
    out = kaggle('config', 'view').stdout
    m = re.search(r'username:\s*(\S+)', out)
    if not m or m.group(1) == 'None':
        raise SystemExit('Chưa cấu hình Kaggle (thiếu username trong ~/.kaggle)')
    return m.group(1)


def git(*args: str) -> str:
    return subprocess.run(['git', *args], cwd=ROOT, text=True, capture_output=True, check=True).stdout.strip()


def build_code(user: str) -> Path:
    out = BUILD / 'code'
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    files = sorted(f for f in git('ls-files', *CODE_PATHS).splitlines() if (ROOT / f).is_file())
    info = {'commit': git('rev-parse', '--short', 'HEAD'), 'branch': git('rev-parse', '--abbrev-ref', 'HEAD'),
            'dirty': bool(git('status', '--porcelain', '--untracked-files=no', '--', *CODE_PATHS)),
            'built_at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'files': len(files)}
    with zipfile.ZipFile(out / 'dcis_code.zip', 'w', zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(ROOT / f, f)
        z.writestr('BUILD_INFO.json', json.dumps(info, indent=2))
    (out / 'BUILD_INFO.json').write_text(json.dumps(info, indent=2))
    meta = {'title': 'DCIS ML code', 'id': f'{user}/{CODE_SLUG}', 'licenses': [{'name': 'unknown'}],
            'subtitle': 'Pipeline huấn luyện mô hình nguy cơ ĐTĐ (đồ án LTHTTM)'}
    (out / 'dataset-metadata.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f'code: {len(files)} file, commit {info["commit"]}{" (có thay đổi chưa commit)" if info["dirty"] else ""}')
    return out


def build_data(user: str, slug: str) -> Path:
    src, title, subtitle, license_ = DATASETS[slug]
    out = BUILD / 'data' / slug
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    if not src.exists():
        raise SystemExit(f'Không thấy {src.relative_to(ROOT)}')
    shutil.copy2(src, out / src.name)
    meta = {'title': title, 'id': f'{user}/{slug}', 'licenses': [{'name': license_}], 'subtitle': subtitle}
    (out / 'dataset-metadata.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    return out


def build_kernel(user: str) -> Path:
    out = BUILD / 'kernel'
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    shutil.copy2(RUNNER, out / RUNNER.name)
    meta = {'id': f'{user}/{KERNEL_SLUG}', 'title': KERNEL_SLUG, 'code_file': RUNNER.name, 'language': 'python',
            'kernel_type': 'script', 'is_private': True, 'enable_gpu': False, 'enable_tpu': False,
            'enable_internet': True,   # pip cài đúng phiên bản xgboost/lifelines
            'dataset_sources': [f'{user}/{CODE_SLUG}', *(f'{user}/{s}' for s in DATASETS)],
            'competition_sources': [], 'kernel_sources': []}
    (out / 'kernel-metadata.json').write_text(json.dumps(meta, indent=2))
    return out


def dataset_exists(ref: str) -> bool:
    return kaggle('datasets', 'status', ref, check=False).returncode == 0


def push_dataset(path: Path, ref: str, message: str, update: bool = True) -> None:
    if dataset_exists(ref):
        if not update:
            print(f'{ref}: đã có, giữ nguyên')
            return
        r = kaggle('datasets', 'version', '-p', str(path), '-m', message, check=False)
    else:
        r = kaggle('datasets', 'create', '-p', str(path), check=False)   # mặc định riêng tư
    print(r.stdout.strip() or r.stderr.strip())
    if r.returncode:
        raise SystemExit(f'Lỗi đẩy {ref}')


def wait_ready(refs: list[str], timeout_s: int = 900) -> None:
    """Kaggle xử lý dataset bất đồng bộ; đẩy kernel khi dataset chưa 'ready' thì kernel không gắn được hoặc dùng bản cũ."""
    import time
    deadline = time.time() + timeout_s
    pending = list(refs)
    while pending and time.time() < deadline:
        pending = [r for r in pending if 'ready' not in kaggle('datasets', 'status', r, check=False).stdout.lower()]
        if pending:
            print('Chờ dataset sẵn sàng:', ', '.join(pending), flush=True)
            time.sleep(15)
    if pending:
        raise SystemExit(f'Dataset chưa sẵn sàng sau {timeout_s} giây: {pending}')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('action', choices=['build', 'push', 'status', 'fetch'])
    ap.add_argument('--update-data', action='store_true', help='tạo phiên bản mới cho các dataset dữ liệu')
    args = ap.parse_args()
    user = kaggle_user()
    kernel_ref = f'{user}/{KERNEL_SLUG}'

    if args.action in ('build', 'push'):
        code, kernel = build_code(user), build_kernel(user)
        data = {slug: build_data(user, slug) for slug in DATASETS}
        print(f'Đã đóng gói vào {BUILD.relative_to(ROOT)}/')
        if args.action == 'push':
            info = json.loads((code / 'BUILD_INFO.json').read_text())
            for slug, path in data.items():
                push_dataset(path, f'{user}/{slug}', 'Cập nhật dữ liệu', update=args.update_data)
            push_dataset(code, f'{user}/{CODE_SLUG}', f'commit {info["commit"]}')
            wait_ready([f'{user}/{CODE_SLUG}', *(f'{user}/{slug}' for slug in DATASETS)])
            r = kaggle('kernels', 'push', '-p', str(kernel), check=False)
            print(r.stdout.strip() or r.stderr.strip())
            if r.returncode:
                raise SystemExit('Lỗi đẩy notebook')
    elif args.action == 'status':
        print(kaggle('kernels', 'status', kernel_ref).stdout.strip())
    elif args.action == 'fetch':
        out = BUILD / 'output'
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        r = kaggle('kernels', 'output', kernel_ref, '-p', str(out), check=False)
        print(r.stdout.strip()[-2000:] or r.stderr.strip())
        for p in sorted(out.rglob('*')):
            if p.is_file():
                print(' ', p.relative_to(out), p.stat().st_size)


if __name__ == '__main__':
    main()
