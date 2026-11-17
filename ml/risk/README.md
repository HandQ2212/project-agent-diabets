# `t2d_risk_5y` — Nguy cơ mắc đái tháo đường típ 2 trong 5 năm (Bước 2)

Mô hình **sống còn (time-to-event)** trên NAGALA: nhãn 0 với theo dõi ngắn là *bị kiểm duyệt*, không phải âm tính,
nên không dùng phân loại nhị phân. Agent gọi mô hình qua `backend/clinical/predictive/risk.py` (luồng A).

## Chạy lại

```sh
pip install -r requirements-ml.txt          # macOS cần thêm: brew install libomp (cho xgboost)
python -m ml.risk.train                     # ~1–2 phút, ghi artifacts/t2d_risk_5y/1.0.0/
python -m pytest ml/tests backend/tests -q
```

Kết quả tái lập (seed 42). Artifact gồm `model.json` (backend nạp), `model_card.json`, `metrics.json`, `calibration.png`.

## Thiết kế

| Bước | Lựa chọn | Lý do |
|---|---|---|
| Làm sạch | 1 = nam (kiểm bằng cờ vòng eo, khớp 100%); vòng eo < 50 cm → thiếu; bỏ `Obesity phenotype`; giữ một đơn vị | Lỗi phát hiện khi khảo sát (HANDOFF §6) |
| Chia tập | 80/20 theo người, phân tầng theo nhãn; CV 5-fold theo người trên train | Chống rò rỉ; ca mắc hiếm (2,4%) |
| Biến thể | `core` (tuổi, giới, BMI, FPG, HbA1c) và `full` (+14 biến: vòng eo, HA, mỡ máu, men gan, rượu, thuốc lá…) | Người dùng chat thường chỉ biết 5 chỉ số cơ bản |
| Mô hình | Cox PH (lifelines) vs XGBoost `survival:cox`; nguy cơ tuyệt đối bằng hazard nền Breslow | Baseline giải thích được vs mô hình phi tuyến |
| Tiêu chí chọn | **IPA** out-of-fold (Brier chuẩn hoá); XGBoost chỉ khi IPA cao hơn ≥ 0,01 | C-index không thấy xác suất bị nén: penalizer 0,1 cho C = 0,90 nhưng IPA chỉ 0,03 |
| Suy luận | Python thuần: Cox từ hệ số; cây XGBoost được trích sang JSON + TreeSHAP tự viết | API không cần xgboost/OpenMP; khớp xgboost 1,3·10⁻⁶ (test kiểm) |

## Kết quả trên tập test (3.090 người, 34 ca mắc trước 5 năm)

| Biến thể | Mô hình | C-index | AUC(5 năm) | Brier(5 năm) | IPA | E/O |
|---|---|---|---|---|---|---|
| core | XGBoost | 0,874 (0,83–0,91) | 0,914 (0,86–0,95) | 0,0134 | 0,062 (−0,02–0,14) | 0,94 |
| full | Cox | 0,882 (0,83–0,92) | 0,918 (0,86–0,96) | 0,0126 | 0,121 (0,05–0,19) | 0,92 |

Ngoặc là khoảng tin cậy 95% bootstrap. E/O = nguy cơ dự đoán trung bình / nguy cơ quan sát Kaplan–Meier (1 là khớp).
So sánh phụ — Logistic Regression mốc 5 năm (bỏ 5.600 người bị kiểm duyệt ở train): AUROC 0,91, ngang mô hình sống còn,
nhưng không dùng triển khai vì loại người theo dõi ngắn gây lệch chọn mẫu.

**Yếu tố quan trọng nhất** (cả hai biến thể): HbA1c, đường huyết lúc đói, rồi BMI/giới/vòng eo.

### Cần nói rõ khi bảo vệ

- Test có ít ca → khoảng tin cậy rộng; với `core`, Cox thực ra có IPA test cao hơn XGBoost (0,084 vs 0,062), nhưng
  không đổi lựa chọn theo test để tránh rò rỉ — chênh lệch nằm trong khoảng tin cậy.
- Nhóm ≥ 60 tuổi chỉ có 140 người ở test: C-index 0,7, mô hình đánh giá thấp nguy cơ (3% so với 5,5% quan sát).
- Kiểm định Schoenfeld: HbA1c, giới, đã từng hút thuốc vi phạm giả định hazard tỷ lệ → HR là mức trung bình theo thời
  gian; nguy cơ 5 năm được kiểm calibration trực tiếp (`calibration.png`).
- Dân số Nhật, FPG < 110 mg/dL, HbA1c < 6,5% → ngoài miền này công cụ **từ chối**, không ngoại suy.
- Dự đoán nguy cơ ≠ chẩn đoán; hệ số là tương quan, không phải nhân quả.

## Hành vi của công cụ (`T2DRiskTool`)

- Chỉ số xét nghiệm bắt buộc có đơn vị (`{"value": 5.9, "unit": "mmol/L"}`); không đoán đơn vị.
- Chọn `full` nếu đủ biến và trong miền, ngược lại `core`; thiếu → `Thiếu thông tin: …` (Clinical Interview dùng
  `missing_inputs()` để hỏi).
- Từ chối: người đã chẩn đoán ĐTĐ, mang thai, FPG ≥ 126 / HbA1c ≥ 6,5% (khuyên xét nghiệm xác nhận), ngoài [min, max] huấn luyện.
- Độ tin cậy: `high` (full, mọi biến trong p1–p99), `medium` (core), `low` (có biến ngoài p1–p99).
- Trả `Prediction`: xác suất 5 năm, khoảng tin cậy (Cox, phương pháp delta), top-5 đóng góp, cảnh báo, hash đầu vào.
