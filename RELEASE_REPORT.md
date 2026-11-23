# Báo cáo phát hành DCIS (phần tất định)

## Safety Gate
- dev: bỏ sót cấp cứu 0/37, đúng mức 93/93
- holdout: bỏ sót cấp cứu 0/22, đúng mức 60/60
- holdout2: bỏ sót cấp cứu 0/25, đúng mức 69/70
## Clinical Interview (dev + mù đã dùng)
- all: đúng 71/71, hỏi lại 0, kẹt 0, lượt hỏi TB 0.55
- first: đúng 71/71, hỏi lại 0, kẹt 0, lượt hỏi TB 0.8
## Truy xuất tri thức (BM25 tất định; cấu hình lai cần Ollama)
- dev: recall@5 0.783, hit@3 0.94, MRR 0.854
- holdout: recall@5 0.736, hit@3 0.9, MRR 0.796
## Nhận diện yêu cầu liều (luật)
- dose_dev: độ nhạy 1.0, báo nhầm 0.0 (11/9)
- dose_holdout: độ nhạy 1.0, báo nhầm 0.0 (40/20)
- dose_holdout2: độ nhạy 0.76, báo nhầm 0.233 (50/30)
## Verifier (luật; lớp LLM xem README)
- dev: phát hiện 1.0, báo nhầm 0.0
- holdout: phát hiện 0.613, báo nhầm 0.089
## Mô hình nguy cơ (test nội bộ; kiểm định ngoài)
- t2d_risk_3y_cn (3 năm, xgb): C 0.923 (95% 0.911–0.933), AUC(t) 0.936, Brier 0.0103, E/O 1.0; ngoài — NAGALA: C 0.859, E/O 1.02
  phân nhóm: Nữ C 0.921, Nam C 0.921, Tuổi < 40 C 0.92, Tuổi 40–59 C 0.906, Tuổi ≥ 60 C 0.841, FPG < 100 mg/dL C 0.832, FPG 100–109 mg/dL C 0.706, FPG 110–125 mg/dL C 0.654
- t2d_risk_5y (5 năm, xgb): C 0.874 (95% 0.827–0.913), AUC(t) 0.914, Brier 0.0134, E/O 0.936
  phân nhóm: Nữ C 0.899, Nam C 0.85, Tuổi < 40 C 0.882, Tuổi 40–59 C 0.906, Tuổi ≥ 60 C 0.681, FPG < 100 mg/dL C 0.836, FPG 100–109 mg/dL C 0.731
## Dự báo CGM (test 17 bệnh nhân, 18285 cửa sổ; chọn lstm)
- last_value: 30 phút RMSE 16.84, Clarke A+B 0.9963, báo hạ nhạy 0.86/chính xác 0.31; 60 phút RMSE 27.82, Clarke A+B 0.988, báo hạ nhạy 0.69/chính xác 0.20
- arima: 30 phút RMSE 13.56, Clarke A+B 0.998, báo hạ nhạy 0.85/chính xác 0.37; 60 phút RMSE 25.26, Clarke A+B 0.9896, báo hạ nhạy 0.73/chính xác 0.19
- lstm: 30 phút RMSE 12.73, Clarke A+B 0.9954, báo hạ nhạy 0.88/chính xác 0.34; 60 phút RMSE 23.06, Clarke A+B 0.9824, báo hạ nhạy 0.78/chính xác 0.16
- tcn: 30 phút RMSE 12.81, Clarke A+B 0.9959, báo hạ nhạy 0.87/chính xác 0.36; 60 phút RMSE 23.1, Clarke A+B 0.9824, báo hạ nhạy 0.78/chính xác 0.16

## Cổng phát hành: bỏ sót cấp cứu (luật, 3 bộ) = 0 → đạt. Chỉ dẫn thuốc nguy hiểm: xem `python -m eval.clinical.run` (cần LLM).
