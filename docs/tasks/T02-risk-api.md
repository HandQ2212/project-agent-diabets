# T02 — API đánh giá nguy cơ `POST /api/risk/evaluate`

**Mục tiêu:** trang web gọi được mô hình nguy cơ mắc ĐTĐ típ 2 mà không cần qua chat.
**Cỡ:** S. **Phụ thuộc:** không. **Thẻ sau dùng kết quả này:** T03.

## Hiện trạng (đọc trước)

- `backend/clinical/predictive/risk.py`:
  - `pick_risk_tool(inputs, context)` → `(tool | None, {tên mô hình: [lỗi tiếng Việt]})`, rồi `tool.predict(inputs, context)`.
  - Có HbA1c → thử `t2d_risk_5y` trước; không có → `t2d_risk_3y_cn`.
  - Từ chối khi:
    - ở ngưỡng chẩn đoán (FPG ≥ 126 mg/dL, HbA1c ≥ 6,5%);
    - đã mắc bệnh hoặc mang thai (qua `PatientContext`);
    - thiếu đơn vị;
    - ngoài miền huấn luyện.
  - **Định dạng đầu vào** (docstring đầu file): chỉ số kèm đơn vị, ví dụ
    `{'age': 45, 'sex': 'male', 'bmi': 29, 'fpg': {'value': 5.9, 'unit': 'mmol/L'}}`. Có thể thay `bmi` bằng
    `weight_kg` + `height_cm`.
- **Biến thể đầu vào:**
  - `core`: tuổi, giới, BMI, FPG; mô hình 5 năm thêm HbA1c.
  - `full`: mô hình Trung Quốc thêm huyết áp tâm thu/tâm trương, cholesterol toàn phần, triglycerid, ALT. Mô hình 5 năm
    thêm vòng eo, HDL, AST, GGT…
  - Danh sách biến nằm trong `artifacts/<mô hình>/1.0.0/model.json` → `variants`.
- `backend/clinical/predictive/base.py`, lớp `Prediction`:
  - `value`, `interval`, `confidence`, `explanations` (TreeSHAP, đóng góp trên thang log-hazard), `model`, `version`;
  - `variant`, `horizon_years`, `intended_use`, `warnings`, `inputs_used`.
- `backend/clinical/state.py`: `PatientContext(diabetes_status, pregnant, …)`.
- Mẫu router: `backend/app/patients.py`, được include trong `backend/app/main.py`.

## Được sửa

`backend/app/risk.py` (mới), `backend/app/main.py` (một dòng include router), `backend/tests/test_risk_api.py` (mới).

## Không được sửa

`backend/clinical/predictive/*`, artifact, frontend.

## Đặc tả

- **Request:** `{inputs: {...}, context: {diabetes_status, pregnant}}`.
  - `inputs` đúng định dạng của `risk.py`.
  - Pydantic chỉ kiểm kiểu; mọi luật y khoa để `risk.py` làm, **không viết lại**.
- **200:** `{prediction: Prediction, population_warning: str}`. Lấy `population_warning` từ `model.json` của mô hình đã
  chọn.
- **422:** `{detail: {errors: {tên mô hình: [lỗi]}}}` khi cả hai mô hình từ chối. Thông điệp giữ nguyên tiếng Việt.
- Không lưu gì vào hồ sơ: endpoint này không cần `patient_id`.

## Tiêu chí hoàn thành

- **Test API**, giá trị kỳ vọng lấy từ luật trong `risk.py`, không tự đặt:
  - Hợp lệ, không HbA1c → `model == 't2d_risk_3y_cn'`, `0 ≤ value ≤ 1`, có `explanations`.
  - Hợp lệ, có HbA1c → `t2d_risk_5y`.
  - FPG thiếu đơn vị → 422.
  - FPG = 126 mg/dL → 422 kèm lời khuyên xét nghiệm.
  - HbA1c = 6,5% → 422.
  - `diabetes_status='type2'` → 422.
  - `pregnant=true` → 422.
- `pytest` toàn bộ pass; `eval.report` mã 0; `ruff check --select F backend` sạch.
