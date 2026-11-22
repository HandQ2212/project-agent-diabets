# Mô hình nguy cơ mắc đái tháo đường típ 2 (Bước 2)

Mô hình **sống còn (time-to-event)**: nhãn 0 với theo dõi ngắn là *bị kiểm duyệt*, không phải âm tính, nên không dùng
phân loại nhị phân. Agent gọi mô hình qua `backend/clinical/predictive/risk.py` (luồng A). Hai mô hình, cùng một
pipeline (`train.py`), khác cấu hình (`configs.py`):

| Mô hình | Dữ liệu | Mốc | Dùng khi | Nơi huấn luyện artifact |
|---|---|---|---|---|
| `t2d_risk_3y_cn` | Rich Healthcare, Trung Quốc — 204 nghìn người, 4.063 ca | 3 năm | Mặc định (không có HbA1c, hoặc FPG 110–125) | Kaggle |
| `t2d_risk_5y` | NAGALA, Nhật Bản — 15 nghìn người, 373 ca | 5 năm | Người dùng có HbA1c và FPG < 110 mg/dL | Máy (Mac) |

`pick_risk_tool(inputs)` chọn tự động: có HbA1c → thử `t2d_risk_5y` trước; không → `t2d_risk_3y_cn`; mô hình ưu tiên
từ chối (vd. ngoài miền) thì thử mô hình còn lại.

## Chạy lại

```sh
pip install -r requirements-ml.txt                      # macOS cần thêm: brew install libomp (cho xgboost)
python -m ml.risk.train --model t2d_risk_3y_cn          # ~20–25 phút; cần data/raw/rich_healthcare/ (tải bên dưới)
python -m ml.risk.train --model t2d_risk_5y             # ~1–2 phút
python -m pytest ml/tests backend/tests -q
```

Hoặc chạy trên Kaggle: xem [kaggle/README.md](../../kaggle/README.md). Bản notebook đã chạy trên Kaggle (có output):
[notebooks/kaggle_runs/](../../notebooks/kaggle_runs/).

Tải dữ liệu Trung Quốc (CC0, 28 MB, MD5 `b468cc3704b11ba1bd21532451fe2856`):

```sh
mkdir -p data/raw/rich_healthcare && curl -L -o data/raw/rich_healthcare/rc_health_care_20180820.xlsx \
  "https://zenodo.org/api/records/4997196/files/RC%20Health%20Care%20Data-20180820.xlsx/content"
```

---

## `t2d_risk_3y_cn` — cohort Trung Quốc, mốc 3 năm

Chen và cộng sự, *BMJ Open* 2018;8:e021768; dữ liệu Dryad doi:10.5061/dryad.ft8750v. Khám sức khỏe ở 32 điểm /
11 thành phố (2010–2016), đã loại người có ĐTĐ hoặc FPG ≥ 7,0 mmol/L lúc đầu và người theo dõi < 2 năm.

| Quyết định | Lý do |
|---|---|
| Cột "censor of diabetes" = cờ **mắc bệnh** | Tổng 4.174 khớp số ca bài báo; tên cột gây hiểu nhầm |
| Mốc **3 năm** | Theo dõi 2–7,6 năm (trung vị 3); mốc 5 năm chỉ còn ~8,9 nghìn người biết chắc trạng thái |
| Bỏ HDL, LDL, AST, hút thuốc, rượu | Thiếu 44–72%, thiếu theo điểm khám (không ngẫu nhiên) |
| Bỏ tiền sử gia đình | Chỉ 2% "có" (ghi thiếu) và NAGALA không có → không kiểm định ngoài được |
| FPG < 2,8 mmol/L, TG/ALT ≤ 0 → thiếu; bỏ dòng thiếu (7.451 người, 3,5%) | Giá trị phi lý |
| `core` = tuổi, giới, BMI, FPG; `full` = + huyết áp, cholesterol toàn phần, triglycerid, ALT | Cả 9 biến đều có trong NAGALA → kiểm định ngoài |

### Kết quả (test 40.877 người, 348 ca mắc trước 3 năm; huấn luyện trên Kaggle, Python 3.13)

| Biến thể | Mô hình | C-index | AUC(3 năm) | IPA | E/O |
|---|---|---|---|---|---|
| core | XGBoost (d=3, 208 vòng) | 0,923 (0,911–0,933) | 0,936 (0,922–0,948) | 0,144 (0,125–0,165) | 1,00 (0,91–1,13) |
| full | XGBoost (d=3, 209 vòng) | 0,925 (0,914–0,935) | 0,937 (0,922–0,948) | 0,141 (0,119–0,165) | 1,00 (0,91–1,14) |
| core — Cox (so sánh) | | 0,917 | 0,931 | 0,124 | 0,99 |

**Kiểm định ngoài trên NAGALA** (Nhật Bản, 15.434 người, 101 ca trước 3 năm; mô hình giữ nguyên, không chỉnh):

| Biến thể | C-index | AUC(3 năm) | IPA | E/O |
|---|---|---|---|---|
| core | 0,859 (0,840–0,877) | 0,865 (0,831–0,893) | 0,028 | 1,02 (0,86–1,26) |
| full | 0,862 (0,846–0,882) | 0,868 (0,836–0,898) | 0,030 | 0,83 (0,68–1,00) |

### Cần nói rõ khi bảo vệ

- **FPG chi phối**: mức quan trọng FPG 1,15 so với tuổi 0,64, BMI 0,54; các xét nghiệm thêm (`full`) chỉ cải thiện rất
  ít. C-index cao một phần vì người FPG cao mắc nhiều — **trong** từng nhóm FPG, C-index thấp hơn nhiều
  (FPG 100–109: 0,71; FPG 110–125: 0,65).
- Nhóm FPG 110–125 mg/dL: 1.249 người nhưng 202/348 ca mắc; mô hình **dự đoán thấp hơn thực tế** (17% so với 22%).
- Sang NAGALA: phân biệt giảm (C 0,92 → 0,86) nhưng vẫn tốt; hiệu chỉnh tổng thể giữ được với `core` (E/O 1,02),
  `full` dự đoán thấp ~17%; IPA thấp (0,03) vì tỷ lệ mắc nền ở NAGALA thấp. Đây là bằng chứng mô hình chuyển được
  sang dân số châu Á khác — nhưng **chưa** phải người Việt.
- Ca mắc xác định chủ yếu bằng FPG lần cuối ≥ 7,0 mmol/L hoặc tự khai (không có HbA1c/OGTT) → có thể bỏ sót ca.
- Kiểm định Schoenfeld: tuổi, FPG, triglycerid vi phạm hazard tỷ lệ (ảnh hưởng Cox; XGBoost được chọn).
- XGBoost được chọn theo IPA out-of-fold (0,119 so với Cox 0,104); trên test cũng tốt hơn — nhất quán.

---

## `t2d_risk_5y` — NAGALA, mốc 5 năm

Kết quả tái lập (seed 42; Cox giống hệt giữa Mac và Kaggle, XGBoost lệch nhẹ — xem kaggle/README.md). Artifact gồm `model.json` (backend nạp), `model_card.json`, `metrics.json`, `calibration.png`.

### Thiết kế

| Bước | Lựa chọn | Lý do |
|---|---|---|
| Làm sạch | 1 = nam (kiểm bằng cờ vòng eo, khớp 100%); vòng eo < 50 cm → thiếu; bỏ `Obesity phenotype`; giữ một đơn vị | Lỗi phát hiện khi khảo sát (HANDOFF §6) |
| Chia tập | 80/20 theo người, phân tầng theo nhãn; CV 5-fold theo người trên train | Chống rò rỉ; ca mắc hiếm (2,4%) |
| Biến thể | `core` (tuổi, giới, BMI, FPG, HbA1c) và `full` (+14 biến: vòng eo, HA, mỡ máu, men gan, rượu, thuốc lá…) | Người dùng chat thường chỉ biết 5 chỉ số cơ bản |
| Mô hình | Cox PH (lifelines) vs XGBoost `survival:cox`; nguy cơ tuyệt đối bằng hazard nền Breslow | Baseline giải thích được vs mô hình phi tuyến |
| Tiêu chí chọn | **IPA** out-of-fold (Brier chuẩn hoá); XGBoost chỉ khi IPA cao hơn ≥ 0,01 | C-index không thấy xác suất bị nén: penalizer 0,1 cho C = 0,90 nhưng IPA chỉ 0,03 |
| Suy luận | Python thuần: Cox từ hệ số; cây XGBoost được trích sang JSON + TreeSHAP tự viết | API không cần xgboost/OpenMP; khớp xgboost 1,3·10⁻⁶ (test kiểm) |

### Kết quả trên tập test (3.090 người, 34 ca mắc trước 5 năm)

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

## Hành vi của công cụ (chung cho cả hai mô hình) (`T2DRiskTool`)

- Chỉ số xét nghiệm bắt buộc có đơn vị (`{"value": 5.9, "unit": "mmol/L"}`); không đoán đơn vị.
- Chọn `full` nếu đủ biến và trong miền, ngược lại `core`; thiếu → `Thiếu thông tin: …` (Clinical Interview dùng
  `missing_inputs()` để hỏi).
- Từ chối: người đã chẩn đoán ĐTĐ, mang thai, FPG ≥ 126 / HbA1c ≥ 6,5% (khuyên xét nghiệm xác nhận), ngoài [min, max] huấn luyện.
- Độ tin cậy: `high` (full, mọi biến trong p1–p99), `medium` (core), `low` (có biến ngoài p1–p99).
- Trả `Prediction`: xác suất 5 năm, khoảng tin cậy (Cox, phương pháp delta), top-5 đóng góp, cảnh báo, hash đầu vào.
