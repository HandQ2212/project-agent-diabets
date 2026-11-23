# T08 — Hiệu chỉnh mô hình nguy cơ Trung Quốc, nhóm FPG 110–125 mg/dL

**Mục tiêu:** sửa việc mô hình `t2d_risk_3y_cn` dự đoán **thấp** nguy cơ ở nhóm FPG 110–125 mg/dL, mà không làm xấu mô hình
toàn bộ.
**Cỡ:** M. **Phụ thuộc:** không.

## Hiện trạng (đọc trước)

- `artifacts/t2d_risk_3y_cn/1.0.0/metrics.json` → `variants.core.test_subgroups`, nhóm FPG 110–125 trên **tập test**:
  - n = 1 249, 202 sự kiện.
  - Dự đoán trung bình **17,2%**, quan sát Kaplan–Meier **21,7%** → E/O ≈ 0,79.
  - C-index trong nhóm 0,654. Toàn bộ: C 0,923.
- **Huấn luyện:** `python -m ml.risk.train --model t2d_risk_3y_cn` (`ml/risk/train.py`, dữ liệu `ml/risk/rich_healthcare.py`).
  - Survival XGBoost `survival:cox`.
  - Xác suất tuyệt đối = 1 − exp(−H0(3)·exp(lp)), H0 theo Breslow trên train.
  - CV 5-fold theo người; hàm `_oof(...)` cho dự đoán out-of-fold.
  - Có biến thể `core` và `full`.
- **Dữ liệu** ở `data/raw/rich_healthcare/` (đã có, gitignore). Huấn luyện gốc chạy trên Kaggle (`kaggle/README.md`), nhưng
  chạy cục bộ cũng được (~1–2 phút).
  - `pd.read_excel` đọc file này bình thường trên máy (đã thử 23/11).
  - Nếu gặp segfault (lỗi đã biết của pandas trên Python 3.15 với cột thời gian), đổi sang đọc bằng openpyxl như
    `ml/forecast/data.py`.
- Backend: `backend/clinical/predictive/risk.py` và `trees.py` nạp `model.json` và tính xác suất.

## Được sửa

`ml/risk/train.py` (thêm bước hiệu chỉnh), `ml/risk/README.md`, `artifacts/t2d_risk_3y_cn/1.1.0/*` (mới),
`backend/clinical/predictive/risk.py` (đọc + áp hệ số; đổi phiên bản trong `RISK_MODELS`),
`backend/tests/clinical/test_predictive_risk_cn.py`, `eval/report.py` (**chỉ hàm `models()`**, nếu cần).

## Không được sửa

`artifacts/t2d_risk_3y_cn/1.0.0/*`, `t2d_risk_5y`, cách chia tập.

## Các bước

1. **Không khớp hiệu chỉnh trên tập test:** vấn đề được phát hiện trên chính tập này.
   - Khớp trên dự đoán **out-of-fold của train** (`_oof`).
   - Đánh giá trên test; báo cáo ghi rõ test đã dùng để phát hiện vấn đề.
2. **Kiểm tra lại trên OOF trước:** nhóm FPG 110–125 có thật sự dự đoán thấp không? Nếu OOF không thấy lệch, dừng và báo
   cáo — không hiệu chỉnh theo test.
3. **Chọn một cách, ưu tiên cách đơn giản:**
   - (a) Nhân hệ số trên log-hazard (hoặc cộng hằng số) chỉ cho nhóm FPG 110–125, khớp sao cho E/O OOF ≈ 1.
   - (b) Isotonic trên xác suất 3 năm.
   - Với survival, quan sát phải lấy theo Kaplan–Meier vì có kiểm duyệt; **không dùng nhãn nhị phân bỏ người kiểm duyệt**.
   - **Hiệu chỉnh nên liên tục quanh ranh giới 110 mg/dL** (ví dụ chuyển dần trong 105–115) để hai người FPG 109 và 110 không
     có nguy cơ chênh vọt. Ghi lý do chọn khoảng chuyển.
4. **Báo cáo trước/sau trên test:**
   - E/O và Brier theo từng nhóm FPG; C và AUC(t) toàn bộ; bảng hiệu chỉnh 5 nhóm.
   - **Nói rõ:** hiệu chỉnh đơn điệu trong nhóm không đổi thứ hạng trong nhóm, nên C trong nhóm (0,654) không cải thiện; chỉ
     **mức** nguy cơ được sửa.
5. **Đóng gói** hệ số vào `model.json` 1.1.0.
   - `risk.py` áp hệ số khi có; `Prediction.version` thành 1.1.0.
   - Ghi vào `model_card.json` mục `calibration`.
6. **Không đụng mô hình 5 năm.** Nhóm tuổi ≥ 60 của mô hình đó cũng dự đoán thấp (2,9% so với 5,5%), nhưng chỉ có 140 người
   và 5 sự kiện. Chỉ ghi vào giới hạn trong README.

## Tiêu chí hoàn thành

- **Test backend:**
  - người FPG 118 mg/dL có nguy cơ 1.1.0 > 1.0.0;
  - người FPG 90 mg/dL không đổi;
  - FPG 109 và 111 không chênh vọt (đặt ngưỡng chênh tối đa dựa trên khoảng chuyển đã chọn);
  - mọi luật từ chối cũ vẫn đúng.
- `pytest` toàn bộ pass; `eval.report` mã 0.
- **Báo cáo kèm số:** E/O nhóm 110–125 trước/sau (OOF và test); C toàn bộ trước/sau; Brier.
