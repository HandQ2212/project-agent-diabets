# Notebook huấn luyện

13 notebook, mỗi notebook một bài toán, đã chạy và giữ nguyên biểu đồ, kết quả. Mở bằng VS Code hoặc Jupyter và chạy từ trên xuống.

| Notebook | Dữ liệu | Hỏi điều gì |
|---|---|---|
| [01_UCI_Trieu_Chung](01_UCI_Trieu_Chung.ipynb) | UCI, Bangladesh | Chỉ từ triệu chứng thì phân loại được tới đâu |
| [02_BRFSS_Khao_Sat](02_BRFSS_Khao_Sat.ipynb) | BRFSS 2021–2023, 5 biến | Chỉ từ lối sống thì được tới đâu |
| [03_MLP_4_Chi_So](03_MLP_4_Chi_So.ipynb) | NHANES 2005–2023, 4 chỉ số | **Mô hình chính trong chat** (MLP) |
| [04_CNN_15_Chi_So](04_CNN_15_Chi_So.ipynb) | NHANES 2005–2023, 15 chỉ số | **Mô hình ở trang Đánh giá mô hình** (CNN 1D) |
| [05_Assignment02_HbA1c_Gia_Lap](05_Assignment02_HbA1c_Gia_Lap.ipynb) | Bộ của Assignment 02 | Đoán HbA1c trên 6,5 từ các chỉ số khác |
| [06_DQN_Giao_Duc](06_DQN_Giao_Duc.ipynb) | Môi trường giả lập | DQN có hơn luật đơn giản không |
| [07_BRFSS_20_Bien](07_BRFSS_20_Bien.ipynb) | BRFSS 2021–2023, 20 biến | Hỏi thêm câu có ích không |
| [08_BRFSS_22_Bien_Huyet_Ap](08_BRFSS_22_Bien_Huyet_Ap.ipynb) | BRFSS 2021, 2023 | Thêm huyết áp và cholesterol |
| [09_NHANES15_Nhieu_Chu_Ky](09_NHANES15_Nhieu_Chu_Ky.ipynb) | NHANES 2011–2023 | Học trên nhiều đợt khảo sát hơn |
| [10_NAGALA_Du_Bao_Mac_Moi](10_NAGALA_Du_Bao_Mac_Moi.ipynb) | NAGALA, Nhật | Dự báo ai sẽ mắc bệnh |
| [11_BRFSS_2015_2023_Lon](11_BRFSS_2015_2023_Lon.ipynb) | BRFSS 9 năm, 3,83 triệu người | Thêm người có ích không |
| [12_Gradient_Boosting_4_Chi_So](12_Gradient_Boosting_4_Chi_So.ipynb) | NHANES 2005–2023, 4 chỉ số | **Ý kiến thứ hai trong chat** (gradient boosting) |
| [13_Ket_Hop_ML_DL](13_Ket_Hop_ML_DL.ipynb) | NHANES 2021–2023 | Nên kết hợp học sâu và học máy thế nào |

Notebook nào cũng theo một cách làm: chia tập trước, học cách chuẩn hóa chỉ trên tập học, so mạng nơ-ron với hồi quy logistic và gradient boosting, chọn mô hình và ngưỡng trên tập chọn mô hình, rồi mới mở tập kiểm tra. Kết quả từng notebook ghi trong [KET_QUA_NANG_CAP.md](KET_QUA_NANG_CAP.md) (01–06; số của 03 và 04 trong đó là của bản cũ) và [KET_QUA_V2.md](KET_QUA_V2.md) (07–11). [KET_QUA_CHAY.md](KET_QUA_CHAY.md) là lần chạy đầu.

Notebook 03, 04, 12, 13 theo thứ tự: lấy dữ liệu, xem dữ liệu (EDA), clean, chia train/validation/test, tiền xử lý, xây model, train, đánh giá. Riêng 13 nạp hai model đã train ở 03 và 12. File mô hình trên web do script tạo ra: mô hình trong chat do `ml/train_nhanes_v3.py` tạo ra, bản 15 chỉ số do `ml/train_nhanes_v2.py`, hai mô hình còn lại do `ml/train.py`, DQN do `ml/rl.py`. Tóm tắt bằng lời ở [docs/3_DU_LIEU_MO_HINH.md](../../docs/3_DU_LIEU_MO_HINH.md).

## Chạy lại

1. Python 3.11, cài `requirements.txt`, thêm `jupyter`, `ipykernel`, `matplotlib`.
2. Tải dữ liệu theo [docs/luu_tru/DATA.md](../../docs/luu_tru/DATA.md) và [NHANES15.md](../../data/metadata/NHANES15.md). Chín năm BRFSS nặng khoảng 9,9 GB.
3. Kết quả mới nằm trong `artifacts/notebook_runs/<bài>/<thời điểm>/`, không ghi đè lần cũ.

Đặt `NOTEBOOK_SMOKE=1` để chạy thử nhanh trên một phần dữ liệu; kết quả lúc đó không dùng để báo cáo.
