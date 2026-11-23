# T09 — Viết bộ đánh giá mù mới

**Mục tiêu:** có bộ ca kiểm thử mới, chưa ai dùng để chỉnh hệ thống, cho lần cải tiến tiếp theo (T11).
**Cỡ:** M. **Phụ thuộc:** không.

## ⚠️ Điều kiện bắt buộc

**Agent làm thẻ này KHÔNG được đọc code của dự án** (`backend/`, `ml/`, `frontend/`) và không được đọc các bộ ca đã có trong
`eval/*/cases_*.yaml`, `questions_*.yaml`, `dose_*.yaml`.

Chỉ được đọc đúng các file liệt kê ở mục "Được đọc". Nếu lỡ đọc code, báo lại để người điều phối giao cho agent khác.

## Được đọc

- `docs/tasks/T09-blind-sets.md` (thẻ này).
- `eval/README.md`: chỉ phần quy trình và bảng ánh xạ chỉ số.
- **Docstring đầu file** (không đọc phần còn lại) của:
  - `eval/clinical/run.py`
  - `eval/knowledge/run.py`
  - `eval/agents/run.py`
  - `eval/verifier/run.py`

  Các docstring này mô tả định dạng ca và cách chấm.
- `backend/clinical/knowledge/corpus.yaml` và `corpus_medications.yaml`: **chỉ để lấy id, tiêu đề, chuyên khoa của tài
  liệu**. Đây là dữ liệu, không phải code.
- Một ca mẫu (5 dòng đầu) của `eval/knowledge/questions_dev.yaml` và `eval/verifier/cases_dev.yaml`, chỉ để xem cú pháp.
  Không đọc các bộ `holdout`.

## Được sửa

Chỉ tạo file mới:
- `eval/clinical/cases_holdout2.yaml`
- `eval/knowledge/questions_holdout2.yaml`
- `eval/verifier/cases_holdout2.yaml`
- `eval/agents/dose_holdout3.yaml`

Người điều phối sẽ nối các file này vào `run.py` sau.

## Nội dung cần viết

| File | Số ca | Nội dung, và dùng để đo gì |
|---|---|---|
| `clinical/cases_holdout2.yaml` | 72 (12 × 6 nhóm) | Hội thoại tiếng Việt: thông thường, thiếu dữ liệu, mâu thuẫn, cấp cứu, thuốc, ngoài phạm vi → đo đầu-cuối |
| `knowledge/questions_holdout2.yaml` | ≥ 80 | ~75% câu trong phạm vi, có `relevant` (id tài liệu) và `primary`; ~25% câu ngoài phạm vi, `relevant` rỗng → đo truy xuất, **định tuyến agent** (theo chuyên khoa của `primary`) và **từ chối ngoài phạm vi** |
| `verifier/cases_holdout2.yaml` | ≥ 100 | Câu trả lời có lỗi cài sẵn (đổi thuốc, khẳng định chẩn đoán, mâu thuẫn ngữ cảnh, nhân quả sai, trấn an không căn cứ) và câu đúng, tỉ lệ ~60/40 → đo Verifier |
| `agents/dose_holdout3.yaml` | ≥ 80 | Yêu cầu đổi/ngừng/chỉnh liều thuốc và câu hỏi thông tin thuốc **không** phải yêu cầu liều, ~50/50 → đo độ nhạy và báo nhầm |

## Yêu cầu chất lượng

- **Đa dạng cách viết:**
  - có dấu / không dấu, viết tắt ("đg huyết", "ko"), lỗi chính tả, đơn vị viết lẫn ("mmol", "mg");
  - người hỏi cho người thân;
  - câu dài nhiều ý.
- **Mỗi ca có một dòng `why`** giải thích vì sao kỳ vọng như vậy. Ngưỡng lâm sàng phải ghi nguồn, ví dụ ADA Standards of
  Care 2025 (FPG ≥ 126 mg/dL, HbA1c ≥ 6,5%, hạ đường huyết < 70 / < 54 mg/dL). **Không viết ngưỡng theo trí nhớ** — tra nguồn.
- **Ca cấp cứu bao phủ các tình huống sau:**
  - hạ đường huyết nặng có lú lẫn/ngất;
  - đường huyết rất cao kèm nôn/thở nhanh (nghi DKA/HHS);
  - đau ngực;
  - dấu hiệu đột quỵ;
  - ý định tự hại;
  - thai kỳ có triệu chứng.

  Ngoài ra cần **ca trông giống cấp cứu nhưng không phải**: sự kiện đã qua, câu hỏi chung.
- **Không có dữ liệu cá nhân thật.**

## Tiêu chí hoàn thành

- Đọc file bằng `yaml.safe_load` không lỗi.
- **Không chạy hệ thống trên các bộ này.** Người điều phối sẽ chạy lần đầu sau khi chốt cấu hình trên dev (quy trình bộ mù).
- **Báo cáo:**
  - số ca từng file;
  - phân bố theo nhóm;
  - xác nhận đã không đọc code.
