# T07 — Loss bất đối xứng để bắt hạ đường huyết sớm hơn (dự báo CGM)

**Mục tiêu:** tăng độ nhạy bắt hạ đường huyết (< 70 mg/dL) của mô hình dự báo CGM mà không tăng nhiều báo nhầm và sai số.
Xuất `glucose_forecast` 1.1.0.
**Cỡ:** M (~15–40 phút huấn luyện trên Apple MPS). **Phụ thuộc:** không.

## Hiện trạng (đọc trước: `ml/forecast/README.md`)

- **Dữ liệu:** ShanghaiT1DM/T2DM ở `data/raw/shanghai_cgm/extracted/` (đã tải, gitignore).
  - Lệnh tải lại có trong README. **Không tải bộ dữ liệu nào khác khi chưa hỏi.**
- **Huấn luyện:** `python -m ml.forecast.train` (~12 phút).
  - Chia theo bệnh nhân 78/17/17.
  - Mốc so sánh: giá trị cuối, ARIMA(8,1,0).
  - LSTM và TCN chọn độ dài lịch sử trên val, chạy 3 seed.
  - Lưới Clarke/Parkes trong `ml/forecast/metrics.py`; KTC 95% bootstrap theo bệnh nhân; ngưỡng báo động chọn trên val (F2).
- **Đang dùng:** 1.0.0 = LSTM, lịch sử 16 điểm (4 giờ). Kết quả test:
  - RMSE 12,73 / 23,06 mg/dL ở 30 / 60 phút.
  - Clarke vùng D ở 60 phút 1,8% (ARIMA 1,0%).
  - **"Dự báo < 70":** độ nhạy 0,45 / **0,15**, độ chính xác 0,68 / 0,66.
  - **Ngưỡng báo động val (< 79 / < 90):** độ nhạy 0,88 / 0,78, độ chính xác 0,34 / 0,16.
- Mạng dự báo **độ lệch so với giá trị cuối, trên thang chuẩn hoá** (`(y − last) / std`) — xem `fit_net` trong
  `ml/forecast/train.py`.
- Backend nạp `artifacts/glucose_forecast/<MODEL_VERSION>/model.json` (`backend/clinical/predictive/forecast.py`).
  `eval/report.py::forecast()` đang đọc đường dẫn cố định `1.0.0`.

## Được sửa

`ml/forecast/nets.py`, `ml/forecast/train.py`, `ml/forecast/README.md`, `ml/tests/test_forecast.py`,
`artifacts/glucose_forecast/1.1.0/*` (mới), `backend/clinical/predictive/forecast.py` (**chỉ hằng `MODEL_VERSION`**),
`eval/report.py` (**chỉ hàm `forecast()`**).

## Không được sửa

`artifacts/glucose_forecast/1.0.0/*` (giữ để so sánh), `ml/forecast/data.py`, `ml/forecast/metrics.py`, cách chia tập.

## Các bước

1. **Loss** trong `nets.py`: `asymmetric_mse(pred_delta, true_delta, last, std, w)`.
   - Đổi về mg/dL: y = last + true_delta·std; ŷ = last + pred_delta·std.
   - Trọng số w khi **y < 70 và ŷ ≥ y**; còn lại trọng số 1. Lấy trung bình như MSE.
   - **Test:** w = 1 trùng MSE; một ca tay có y = 60, ŷ = 80 thì nhân đúng w; y = 60, ŷ = 50 thì không nhân.
2. **Ghi trước tiêu chí chọn w** (vào README, **trước khi chạy**). Ví dụ:
   - Tối đa F2 của "dự báo < 70", lấy trung bình 30/60 phút **trên val**.
   - Với điều kiện RMSE val trung bình không tăng quá 5% so với w = 1.
3. **Lưới w ∈ {1, 2, 3, 5}**, cùng kiến trúc và lịch sử đã chọn (LSTM, 16 điểm), 3 seed mỗi w. Thêm cờ dòng lệnh, ví dụ
   `--hypo-weights 1,2,3,5`.
4. **Chỉ dùng test để báo cáo, không để chọn.**
   - So sánh w đã chọn với w = 1 trên cùng 18 285 cửa sổ test: RMSE, MARD, Clarke/Parkes theo vùng, hạ đường huyết theo cả
     hai cách ("< 70" và ngưỡng báo động val), KTC bootstrap của chênh lệch RMSE.
   - Ghi rõ: tập test đã được xem ở 1.0.0, nên đây không còn là ước lượng mù.
5. **Xuất `1.1.0`:** `model.json` gọn, `metrics.json`, `model_card.json` ghi loss và w.
   - Đổi `MODEL_VERSION = '1.1.0'` **chỉ khi** w được chọn ≠ 1 theo tiêu chí val.
   - Ngược lại: vẫn xuất 1.1.0 để lưu kết quả, giữ backend ở 1.0.0, ghi lý do.
6. Sửa `eval/report.py::forecast()` để đọc phiên bản `MODEL_VERSION` thay cho chuỗi cố định.

## Tiêu chí hoàn thành

- `pytest` toàn bộ pass. Có test numpy khớp torch cho mô hình mới — `test_numpy_inference_matches_torch` đã có, đặt
  `torch.set_num_threads(1)`.
- `eval.report` mã 0 và in mục dự báo CGM của phiên bản đang dùng.
- README có bảng trước/sau và tiêu chí đã ghi trước.
- **Báo cáo kèm số đo:** w được chọn; độ nhạy và độ chính xác ở 30/60 phút theo hai cách; RMSE; Clarke D.
