# T05 — API tải file CGM: lưu, tính chỉ số, dự báo

**Mục tiêu:** `POST /api/patients/{id}/cgm/upload` nhận file, lưu chuỗi vào hồ sơ (có đồng ý), trả chỉ số CGM và dự báo.
**Cỡ:** S. **Phụ thuộc:** T04 đã merge.

## Hiện trạng (đọc trước)

- `backend/app/patients.py`, router `/api/patients`:
  - Đã có `GET /{pid}/forecast`.
    - Chỉ dự báo khi người dùng đã chẩn đoán típ 1/2, không mang thai.
    - Lần đo phải có nguồn `cgm` trong 24 giờ.
  - `GET /{pid}/monitoring` **bỏ qua** lần đo nguồn `cgm`, vì phần thống kê thiết kế cho SMBG.
  - Hồ sơ demo có `POST /{pid}/demo-cgm`.
- **Lưu lần đo:** `store.add_observation(pid, ObservationIn(type='blood_glucose', value, unit='mg/dL', source='cgm',
  measured_at), actor=...)`.
  - Cần đồng ý `store_health_data`, thiếu thì `ConsentRequired` → 403 qua `_guard`.
  - Mỗi thao tác tự ghi audit.
- **Dự báo:** `backend/clinical/predictive/forecast.py::forecast(readings, now)`.
  - Cần **16 điểm × 15 phút liên tục (4 giờ)**, lần đo cuối ≤ 20 phút trước `now`.
  - Không đủ điều kiện → `ForecastUnavailable(reason)`.
  - **Không đổi điều kiện này** (ví dụ thành "8 điểm"): mô hình được huấn luyện với 16 điểm.
- Chỉ số: `backend/clinical/tools/cgm.py::glucose_metrics`. Parser: `backend/clinical/tools/cgm_import.py` (T04).
- **Thư viện:** `python-multipart` **chưa cài** — FastAPI cần nó để nhận `UploadFile`. Có thể cần `openpyxl` (xem báo cáo
  T04).

## Được sửa

`backend/app/patients.py` (thêm endpoint), `requirements.txt` (sau khi người dùng đồng ý),
`backend/tests/clinical/test_cgm_upload.py` (mới).

## Không được sửa

`forecast.py`, `cgm.py`, `cgm_import.py`, `store.py`, frontend.

## Phải hỏi người dùng

Cài `python-multipart` (và `openpyxl` nếu T04 cần) vào venv và thêm vào `requirements.txt`.

## Đặc tả

1. **Nhận một file `multipart/form-data`.**
   - Kiểm kích thước trước khi đọc hết (≤ 5 MB).
   - Gọi `parse_cgm_file`. Lỗi parser → 422 kèm thông điệp tiếng Việt.
2. **Thiếu đồng ý `store_health_data` → 403**, không parse, không lưu.
3. **Ghi dữ liệu.**
   - Bỏ lần đo đã có cùng thời điểm (±1 phút) để tải lại không bị nhân đôi.
   - Lưu `source='cgm'`, actor `user`.
   - Audit một dòng `cgm_upload`: số dòng nhận, bỏ, trùng, định dạng.
4. **Trả về:**
   - `{imported, skipped, duplicates, warnings, metrics, forecast | null, forecast_reason | null}`;
   - `metrics` = `glucose_metrics` trên **toàn bộ** lần đo CGM của hồ sơ, kèm cờ `sufficient`;
   - `forecast` = gọi `forecast()` với `now` là thời điểm hiện tại. Dữ liệu cũ hơn 20 phút thì trả `forecast_reason`
     (tải file lịch sử thường rơi vào trường hợp này — đúng hành vi).
5. **Không lưu kết quả dự báo** làm dữ kiện. Nếu muốn lưu thì dùng bảng `predictions` có model + version, không dùng bảng
   `observations`.

## Tiêu chí hoàn thành

- **Test:**
  - không đồng ý → 403;
  - file hợp lệ → lưu đúng số dòng, có metrics;
  - tải lại cùng file → `duplicates` = tổng, không lưu thêm;
  - file sai định dạng → 422;
  - dữ liệu kết thúc vừa xong → có `forecast`;
  - dữ liệu cũ → `forecast_reason`;
  - `GET /monitoring` vẫn không chứa lần đo CGM.
- `pytest` toàn bộ pass; `eval.report` mã 0.
