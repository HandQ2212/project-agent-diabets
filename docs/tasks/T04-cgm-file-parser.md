# T04 — Parser file xuất CGM (LibreView, Dexcom Clarity)

**Mục tiêu:** đọc file CSV/XLSX do phần mềm CGM xuất ra, thành chuỗi `(thời điểm, mg/dL)` sạch. Chỉ là thư viện thuần; chưa có
API hay giao diện.
**Cỡ:** M. **Phụ thuộc:** không. **Thẻ sau dùng kết quả này:** T05.

## Hiện trạng (đọc trước)

- `backend/clinical/tools/cgm.py` **đã có từ Bước 1, đừng viết lại**:
  - `Reading(at, mgdl)`.
  - `glucose_metrics(readings, interval_minutes)`: TIR, TBR < 70 và < 54, TAR > 180 và > 250, CV, GMI = 3,31 + 0,02392 ×
    trung bình mg/dL.
  - Đủ dữ liệu khi ≥ 14 ngày và ≥ 70% thời gian có đo, theo Battelino 2019.
  - `daily_trend`, `window_exceedance`. Test ở `backend/tests/clinical/test_cgm.py`.
- `backend/clinical/tools/units.py`: quy đổi mmol/L → mg/dL (hệ số 18,016). **Dùng hàm này, không tự nhân.**
- Kinh nghiệm đọc Excel trong dự án: `pandas.read_excel` segfault trên Python 3.15 khi chuyển cột thời gian. Đọc `.xlsx` bằng
  `openpyxl` trực tiếp (xem `ml/forecast/data.py::_rows`). `openpyxl` đã có trong venv nhưng **chưa có** trong
  `requirements.txt` của API.

## Được sửa

`backend/clinical/tools/cgm_import.py` (mới), `backend/tests/clinical/test_cgm_import.py` (mới),
`backend/tests/clinical/fixtures/cgm/*` (mới).

## Không được sửa

`backend/clinical/tools/cgm.py`, `requirements.txt`. Nếu cần `openpyxl` cho API, ghi vào báo cáo để T05 thêm.

## Đặc tả

1. `parse_cgm_file(data: bytes, filename: str) -> CGMImport`, gồm:
   - `readings: list[Reading]` đã sắp xếp, bỏ trùng thời điểm;
   - `source_format: 'libreview' | 'dexcom_clarity'`;
   - `unit_detected`;
   - `skipped: dict[lý do, số dòng]`;
   - `warnings: list[str]` tiếng Việt.
2. **Định dạng cột phải lấy từ nguồn chính thức**, không đoán:
   - File xuất mẫu hoặc trang hướng dẫn của Abbott LibreView và Dexcom Clarity.
   - Ghi URL nguồn trong docstring.
   - Nếu không tìm được nguồn, **dừng và hỏi người dùng** xin file xuất mẫu của chính họ (đã xoá thông tin cá nhân).
3. **Đơn vị** đọc từ header hoặc tên cột. Không xác định được → `ValueError` với thông điệp tiếng Việt. **Không đoán theo độ
   lớn giá trị.**
4. **Dòng không phải glucose cảm biến** (ghi chú, insulin, carb, quét tay, hiệu chuẩn) → bỏ và đếm vào `skipped`.
5. **Giá trị "Low"/"High"/"LO"/"HI":** bỏ và ghi cảnh báo, không gán số.
6. **Múi giờ:**
   - File có offset → chuyển về UTC.
   - Không có → nhận tham số `tz` (mặc định `Asia/Ho_Chi_Minh`) và ghi cảnh báo "đã giả định múi giờ".
7. **Giới hạn:** tối đa 5 MB và 100 000 dòng. Quá thì `ValueError`.

## Kiểm thử

- Fixture **tự tạo, dữ liệu giả**, theo đúng header của nguồn ở mục 2. Tuyệt đối không dùng dữ liệu người thật.
- Mỗi định dạng ít nhất một file mg/dL và một file mmol/L.
- Các ca test:
  - đơn vị mmol/L được quy đổi đúng (so với `units.py`);
  - dòng sự kiện bị bỏ;
  - Low/High bị bỏ kèm cảnh báo;
  - trùng thời điểm;
  - thiếu đơn vị → lỗi;
  - file quá lớn → lỗi;
  - file lạ → lỗi "không nhận ra định dạng".
- Kết quả đi tiếp vào `glucose_metrics` không lỗi.

## Tiêu chí hoàn thành

`pytest` toàn bộ pass; `ruff check --select F backend` sạch; docstring có URL nguồn định dạng.
