# Huấn luyện trên Kaggle

Notebook [`risk_model.ipynb`](risk_model.ipynb) chạy pipeline `ml/risk` (Bước 2) cho từng mô hình trong
`ml/risk/configs.py`. Notebook **không chứa code huấn luyện riêng**: chỉ gọi `ml.risk.train.run`, rồi trình bày EDA,
kết quả, kiểm định ngoài, so sánh với artifact trong repo và demo `T2DRiskTool`. Sửa mô hình thì sửa trong `ml/`.

| Mô hình | Dữ liệu | Mốc | Ghi chú |
|---|---|---|---|
| `t2d_risk_3y_cn` | Rich Healthcare, Trung Quốc (211 nghìn người, CC0) | 3 năm | Không có HbA1c; kiểm định ngoài trên NAGALA |
| `t2d_risk_5y` | NAGALA, Nhật Bản (15 nghìn người) | 5 năm | Có HbA1c; chỉ FPG < 110 mg/dL |

## File

| File | Vai trò |
|---|---|
| `make_notebook.py` | Sinh `risk_model.ipynb`. **Sửa notebook ở đây** rồi chạy `python kaggle/make_notebook.py` |
| `risk_model.ipynb` | Notebook chung; chọn mô hình bằng biến môi trường `DCIS_MODEL` (`DCIS_QUICK=1` để thử nhanh) |
| `run_on_kaggle.py` | Kernel Kaggle (dạng script): chạy notebook cho từng mô hình bằng nbconvert, lưu `.ipynb` + `.html` có output |
| `push.py` | Đóng gói, đẩy dataset + kernel, xem trạng thái, tải kết quả |

## Quy trình

Một lần: `pip install kaggle` (đã có trong `.venv`), token Kaggle ở `~/.kaggle/` (kaggle.com → Settings → API).
Không commit token.

```sh
git commit ...                       # BUILD_INFO ghi mã commit; thay đổi chưa commit sẽ bị đánh dấu "dirty"
python kaggle/push.py push           # đóng gói → cập nhật dataset mã nguồn → đẩy kernel → Kaggle tự chạy
python kaggle/push.py status         # queued / running / complete / error
python kaggle/push.py fetch          # tải về build/kaggle/output/: <mô hình>_kaggle_run.ipynb/.html + artifacts/
```

`python kaggle/push.py build` chỉ đóng gói vào `build/kaggle/` để xem trước, không gửi gì.

| Trên Kaggle (đều **riêng tư**) | Nội dung |
|---|---|
| dataset `dcis-ml-code` | `dcis_code.zip`: file Git theo dõi trong `ml/`, `kaggle/`, `backend/clinical/`, test, `artifacts/`, requirements; `BUILD_INFO.json` |
| dataset `nagala-cohort` | `nagala.xlsx` — chỉ tạo lần đầu; `--update-data` để tạo phiên bản mới |
| dataset `rich-healthcare-cohort` | `rc_health_care_20180820.xlsx` (Dryad doi:10.5061/dryad.ft8750v, CC0) |
| kernel `dcis-risk-models` | CPU, bật Internet để `pip install` đúng `xgboost==3.4.1`, `lifelines==0.30.3` |

Kernel cũ `dcis-t2d-risk-5y` (notebook, chỉ NAGALA) không còn dùng; có thể xoá trên Kaggle.

## Chạy trên máy

```sh
DCIS_MODEL=t2d_risk_5y jupyter lab kaggle/risk_model.ipynb
```

Kết quả ghi vào `build/notebook_run/`, không ghi đè artifact trong repo.

## Tái lập giữa máy và Kaggle

Cox tất định — artifact giống hệt giữa Mac và Kaggle. XGBoost lệch nhẹ giữa CPU ARM (Mac) và x86 (Kaggle) do khác
biệt số thực; khi hai cấu hình siêu tham số gần hoà, lựa chọn có thể đổi (đã gặp: NAGALA core chọn 232 thay vì 157
vòng, C-index 0,8727 so với 0,8742). Artifact trong repo ghi môi trường đã huấn luyện trong `model_card.json`.
