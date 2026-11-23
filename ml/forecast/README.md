# Dự báo đường huyết từ CGM (Bước 10)

Dự báo CGM **30 và 60 phút** tới. So sánh: giá trị cuối → ARIMA → LSTM → TCN. Mô hình chọn được xuất ra JSON, backend chạy
bằng numpy (`backend/clinical/predictive/forecast.py`).

## Dữ liệu

**ShanghaiT1DM / ShanghaiT2DM** (Zhao và cs., *Scientific Data* 2023; doi:10.6084/m9.figshare.c.6310860), **CC BY 4.0**.
- 12 người T1DM, 100 người T2DM, Thượng Hải. 125 kỳ đo, 3–14 ngày mỗi kỳ, **15 phút/điểm**.
- 128 170 lần đo (13 ô trống), 39,6–475,2 mg/dL. 3,0% lần đo < 70, 1,0% < 54.
- Tải (3,7 MB, MD5 `4bfb61cfa506b48155fd9e841ee48e21`) vào `data/raw/shanghai_cgm/` (gitignore, không phân phối lại):

```bash
mkdir -p data/raw/shanghai_cgm && curl -L -o data/raw/shanghai_cgm/diabetes_datasets.zip https://ndownloader.figshare.com/files/42966622
```

```bash
unzip -q data/raw/shanghai_cgm/diabetes_datasets.zip -d data/raw/shanghai_cgm/extracted
```

## Quy trình (`python -m ml.forecast.train`, ~12 phút trên Apple MPS)

1. **Chia theo bệnh nhân** 70/15/15, phân tầng típ (seed 42): 78/17/17 người; test có 2 người T1DM + 15 T2DM. Mọi kỳ đo
   của một người đi cùng nhau.
2. **Đoạn liên tục:** khoảng trống bất kỳ (≠ 15 phút) hoặc ô trống cắt đoạn. Không nội suy. Cửa sổ không vắt qua hai đoạn.
3. **Cùng tập cửa sổ đánh giá** cho mọi phương pháp: cửa sổ có đủ lịch sử dài nhất (6 giờ); mô hình dùng lịch sử ngắn hơn
   lấy phần cuối của cùng cửa sổ, nên cùng mục tiêu, cùng mẫu.
4. **Mốc:**
   - giá trị cuối;
   - ARIMA(p,1,0) hệ số chung, bình phương tối thiểu trên mọi cửa sổ train, chọn p trên val. Không khớp ARIMA riêng từng
     cửa sổ vì vài giờ lịch sử cho ước lượng rất nhiễu.
5. **LSTM** (2 lớp × 64) và **TCN** (tích chập nhân quả giãn 1-2-4-8, 32 kênh, khối dư):
   - Đầu vào chỉ là CGM đã chuẩn hoá theo train. Đầu ra là độ lệch so với giá trị cuối cho 4 bước (trực tiếp đa bước), loss
     MSE.
   - Chọn độ dài lịch sử {2, 3, 4, 6 giờ} trên val (seed 0), rồi 3 seed. Dừng sớm theo RMSE val.
6. **Chọn mô hình xuất:** mạng có RMSE val trung bình thấp nhất, lấy seed tốt nhất trên val. **Test chỉ dùng để báo cáo.**
7. **Ngưỡng báo động hạ đường huyết** cho từng phương pháp và từng mốc:
   - Chọn trên val, tối đa F2 (bỏ sót nặng hơn báo nhầm), lưới 70–120 mg/dL.
   - Lý do: mô hình MSE kéo dự báo về trung bình nên "dự báo < 70" bỏ sót nhiều.
8. **Chỉ số trên test:**
   - RMSE, MAE, MARD.
   - **Lưới Clarke** và **Parkes** (típ 1/2 theo người), chép từ gói R `ega` (CRAN).
   - Bắt hạ đường huyết < 70 theo cửa sổ.
   - KTC 95% **bootstrap theo bệnh nhân** cho RMSE và cho chênh lệch so với ARIMA.

## Kết quả (test: 17 bệnh nhân)

Cùng 18 285 cửa sổ test. Hạ đường huyết là giá trị thật < 70 tại mốc dự báo: 463 sự kiện ở 30 phút, 460 ở 60 phút (2,5%).
Khoảng trong ngoặc là KTC 95% bootstrap theo bệnh nhân.

| Phương pháp | RMSE 30′ | RMSE 60′ | MARD 30′ / 60′ | Clarke A 60′ | Clarke A+B 60′ | Parkes A+B 60′ |
|---|---|---|---|---|---|---|
| Giá trị cuối | 16,84 (15,1–18,6) | 27,82 (24,6–30,7) | 8,7% / 14,4% | 75,7% | 98,8% | 99,6% |
| ARIMA(8,1,0) | 13,56 (12,4–14,6) | 25,26 (22,6–27,6) | 7,6% / 13,6% | 77,9% | 99,0% | 99,8% |
| **LSTM** (chọn, lịch sử 4 giờ) | **12,73** (11,9–13,5) | **23,06** (21,1–24,8) | 7,3% / 13,1% | 79,1% | 98,2% | 99,9% |
| TCN (lịch sử 3 giờ) | 12,81 (12,0–13,7) | 23,10 (21,0–24,9) | 7,2% / 12,9% | 79,3% | 98,2% | 99,9% |

- **Mạng so với ARIMA** (KTC 95% của chênh lệch RMSE):
  - LSTM: −0,8 mg/dL ở 30 phút (−1,16 đến −0,50); −2,2 mg/dL ở 60 phút (−3,02 đến −1,30).
  - TCN: tương tự.
  - Cải thiện có thật nhưng nhỏ.
- **Giữa hai mạng:** LSTM và TCN gần như bằng nhau. Độ lệch chuẩn giữa 3 seed là 0,04–0,07 mg/dL. Chọn LSTM theo RMSE val
  (20,05 so với 20,19).
- **Theo típ:** T1DM khó hơn (LSTM 60 phút: RMSE 27,7 ở T1DM, 22,7 ở T2DM). Nhưng T1DM chỉ có 2 người và 1 370 cửa sổ.
- **Clarke vùng D tăng ở mạng (1,8% so với 1,0% của ARIMA).** Vùng D là "không phát hiện được giá trị cần xử trí".
  - Nguyên nhân: mạng học bằng MSE kéo dự báo về trung bình. Một chuỗi giảm đều 180 → 85 được dự báo chững lại quanh
    83–87, thay vì tiếp tục giảm.
  - Đây là đánh đổi chính của Bước 10: RMSE tốt hơn nhưng phản ứng với hạ đường huyết kém hơn.

**Bắt hạ đường huyết** (độ nhạy / độ chính xác trên test):

| Phương pháp | "dự báo < 70" 30′ | "dự báo < 70" 60′ | Ngưỡng báo động (val, F2) 30′ | Ngưỡng báo động 60′ |
|---|---|---|---|---|
| Giá trị cuối | 0,62 / 0,62 | 0,46 / 0,45 | < 76: 0,86 / 0,31 | < 78: 0,69 / 0,20 |
| ARIMA | 0,71 / 0,48 | 0,48 / 0,32 | < 74: 0,85 / 0,37 | < 79: 0,73 / 0,19 |
| **LSTM** | 0,45 / 0,68 | **0,15** / 0,66 | < 79: **0,88** / 0,34 | < 90: **0,78** / 0,16 |
| TCN | 0,48 / 0,68 | 0,14 / 0,66 | < 78: 0,87 / 0,36 | < 89: 0,78 / 0,16 |

- Nếu chỉ dùng "dự báo < 70", mạng bỏ sót 85% ca hạ đường huyết ở 60 phút.
- Ngưỡng báo động chọn trên val nâng độ nhạy lên 0,78–0,88, đổi lại nhiều báo nhầm: cứ khoảng 6 lần báo ở 60 phút mới có 1
  lần đúng.
- Vì vậy hệ thống chỉ dùng cảnh báo để **nhắc đo lại**, và nói thẳng rằng cảnh báo hay báo nhầm.
- Hướng cải thiện: loss có trọng số vùng thấp, hoặc bộ phân loại hạ đường huyết riêng; thêm bữa ăn/insulin; thêm dữ liệu T1D
  5 phút.

## Dùng trong hệ thống

- `GET /api/patients/{id}/forecast` chỉ dự báo khi:
  - người dùng đã chẩn đoán típ 1/2, không mang thai;
  - nguồn `cgm`, đủ lịch sử liên tục 15 phút (±3 phút; CGM 5 phút được lấy điểm gần mốc);
  - lần đo cuối ≤ 20 phút;
  - giá trị trong miền dữ liệu huấn luyện.
- Không đủ điều kiện thì trả lý do bằng lời. **Người chỉ đo đầu ngón tay → không dự báo**, trang Theo dõi chỉ phân tích xu
  hướng (REBUILD).
- **Kết quả** gồm:
  - điểm dự báo kèm **khoảng 80%**, lấy từ phân vị sai số trên val; đây là khoảng chung, không phải của riêng từng người;
  - cảnh báo "có thể xuống dưới 70" theo ngưỡng báo động, kèm câu nói rõ cảnh báo hay báo nhầm và chỉ nhắc **đo lại bằng
    máy**; không gợi ý liều.
- **Hồ sơ demo:** nút nạp 24 giờ **CGM giả lập** (ổn định / đang giảm) để thử giao diện. Chuỗi giả lập không dùng để đánh giá.
- **Thống kê SMBG và Isolation Forest (Bước 9) bỏ qua lần đo nguồn `cgm`,** để 96 điểm/ngày không lấn át lần đo rời rạc.

## Giới hạn

- Một trung tâm, chủ yếu T2DM. Test chỉ có 2 người T1DM, nên số theo típ 1 rất nhiễu.
- Lấy mẫu 15 phút; không dùng bữa ăn, insulin, vận động. Bộ có ghi bữa ăn/insulin dạng văn bản, để mở rộng sau.
- Hạ đường huyết hiếm (~3% cửa sổ). Ngưỡng báo động đổi độ nhạy lấy nhiều báo nhầm.
- Chưa kiểm định ngoài, ví dụ trên bộ T1D 5 phút như BrisT1D/HUPA-UCM; xem [docs/CGM_DATASETS.md](../../docs/CGM_DATASETS.md).
- Huấn luyện chạy trên máy cục bộ (Apple MPS, vài phút), không cần Kaggle như dự kiến ban đầu.
