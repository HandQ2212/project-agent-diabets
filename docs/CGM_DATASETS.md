# Dữ liệu CGM công khai cho Bước 10 (dự báo đường huyết 30/60 phút, phát hiện hạ đường huyết)

Khảo sát 22/11/2026 (chỉ tra cứu — chưa tải bộ nào). "Chưa xác minh" = không tìm được ở nguồn gốc.
Yêu cầu của dự án: huấn luyện trên Kaggle (notebook riêng tư), báo cáo kết quả tổng hợp trong đồ án, không phân phối lại dữ liệu.

## Đề xuất

1. **ShanghaiT1DM / ShanghaiT2DM** (Zhao và cs., *Scientific Data* 2023) — bộ chính.
   - 100 người T2D + 12 người T1D, Thượng Hải; **bộ CGM T2D châu Á mở duy nhất tìm được** — khớp hướng T2D và cohort
     Trung Quốc của mô hình nguy cơ.
   - **CC BY 4.0**, tải trực tiếp trên figshare, không cần đăng ký; ~3,7 MB.
   - Có bữa ăn (giờ, khối lượng), insulin, thuốc uống, đường huyết mao mạch, HbA1c, lipid, biến chứng.
   - Hạn chế: lấy mẫu **15 phút** (30 phút = 2 bước, 60 phút = 4 bước), mỗi kỳ chỉ 3–14 ngày, T2D ít hạ đường huyết →
     bài toán phát hiện hạ đường huyết mất cân bằng nặng.
2. **Một bộ T1D 5 phút, giấy phép mở** — bổ sung cho LSTM/TCN và bài toán hạ đường huyết:
   **BrisT1D-Open** (24 người, ~6 tháng, CC BY 4.0), **HUPA-UCM** (25 người, CC BY 4.0) hoặc **AZT1D** (25 người, AID,
   CC BY 4.0). Cần nhiều người hơn → **REPLACE-BG / DCLP3** của Jaeb (hàng trăm người; Terms of Use chỉ yêu cầu câu
   attribution riêng của từng study, không phải giấy phép CC).

Không đề xuất: OhioT1DM (DUA, máy chủ gỡ 5/2024, 12 người), DiaTrend (Synapse, cần duyệt), T1DEXI (Vivli, người đứng
đơn phải là PI, có thể chỉ phân tích trong môi trường bảo mật), AI-READI (giấy phép cấm chia sẻ cho bên thứ ba → đưa lên
Kaggle có thể vi phạm), T1DiabetesGranada (DUA, không có insulin/carb).

## Bảng so sánh

| Bộ | Đối tượng | Lấy mẫu | Truy cập | Giấy phép | Kaggle riêng tư / đồ án |
|---|---|---|---|---|---|
| ShanghaiT1DM/T2DM | 12 T1D + 100 T2D, Trung Quốc | 15 phút, 3–14 ngày/kỳ | Tải trực tiếp | CC BY 4.0 | Được (trích dẫn) |
| BrisT1D (bản Open) | 24 T1D 18–26 tuổi, Anh | 5 phút, ~6 tháng | Tải trực tiếp | CC BY 4.0 | Được — dùng bản data.bris, không dùng bản cuộc thi Kaggle (luật thi chưa xác minh) |
| HUPA-UCM | 25 T1D, Tây Ban Nha | Libre 2, ≥ 14 ngày | Tải trực tiếp | CC BY 4.0 | Được |
| AZT1D | 25 T1D dùng AID, Mỹ | 5 phút | Tải trực tiếp | CC BY 4.0 | Được |
| Jaeb (REPLACE-BG, DCLP3…) | 100–200+ T1D/nghiên cứu, Mỹ | 5 phút, nhiều tháng | Tải sau khi đồng ý ToU | Jaeb Terms of Use (attribution) | Được, không đưa dữ liệu thô ra công khai |
| CGMacros | 15 khỏe mạnh, 16 tiền ĐTĐ, 14 T2D, Mỹ | Libre 15 phút + Dexcom 5 phút, ~10 ngày | PhysioNet mở | CC BY-NC-SA 4.0 | Đồ án phi thương mại: được |
| D1NAMO | 9 T1D + 20 khỏe mạnh | ngắn | Zenodo | CC BY-SA 4.0 | Được; rất ít dữ liệu |
| OhioT1DM | 12 T1D, Mỹ | 5 phút, 8 tuần | DUA (form) | DUA nghiên cứu — chi tiết chưa xác minh | Kaggle: chưa xác minh |
| DiaTrend | 54 T1D, Mỹ | 5 phút, rất dài | Synapse, cần duyệt | Synapse Conditions of Use — chưa xác minh | Chưa xác minh |
| T1DEXI | ~500 T1D, Mỹ | 5 phút, 4 tuần | Vivli (PI, DUA) | DUA Vivli | Gần như không thể |
| AI-READI | ~1–2 nghìn, có T2D, Mỹ | Dexcom G6 | Đăng nhập, giấy phép riêng | Cấm chia sẻ bên thứ ba | Có thể vi phạm |

## Nguồn

- Shanghai: https://pmc.ncbi.nlm.nih.gov/articles/PMC9849330/ · https://doi.org/10.6084/m9.figshare.c.6310860 ·
  giấy phép: https://api.figshare.com/v2/articles/21600933
- BrisT1D: https://data.bris.ac.uk/data/dataset/33z5jc8fa6tob21ptrugzqog08 · https://arxiv.org/abs/2507.17757
- HUPA-UCM: https://data.mendeley.com/datasets/3hbcscwz44 · AZT1D: https://data.mendeley.com/datasets/gk9m674wcx/1
- Jaeb: https://public.jaeb.org/datasets/diabetes · Terms of Use (ví dụ): https://public.jaeb.org/dataset/535
- CGMacros: https://physionet.org/content/cgmacros/ · D1NAMO: https://zenodo.org/records/5651217
- OhioT1DM: https://webpages.charlotte.edu/rbunescu/ohiot1dm.html · DiaTrend: https://pmc.ncbi.nlm.nih.gov/articles/PMC10447420/
- T1DEXI/Vivli: https://vivli.org/resources/requestdata/ · AI-READI: https://docs.aireadi.org/docs/3/about
- GlucoBench (tổng hợp nhiều bộ): https://github.com/IrinaStatsLab/GlucoBench

## Việc cần làm khi tới Bước 10 (đã làm 23/11/2026 — xem `ml/forecast/README.md`; huấn luyện cục bộ, không cần Kaggle)

Tải ShanghaiT1DM/T2DM (figshare, 3,7 MB) vào `data/raw/shanghai_cgm/` (gitignore), đẩy lên Kaggle như dataset riêng
tư, chia tập **theo bệnh nhân**, baseline (giá trị cuối, ARIMA) → LSTM → TCN; chỉ số RMSE/MAE, Clarke/Parkes error grid,
độ nhạy/độ chính xác bắt hạ đường huyết. Cần hỏi người dùng trước khi tải.
