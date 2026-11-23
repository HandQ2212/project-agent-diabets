# HANDOFF — Bối cảnh để tiếp tục ở phiên chat khác

> Cập nhật: 23/11/2026 (đã xong mọi bước của REBUILD, gồm Bước 10 dự báo CGM). Mở phiên mới, bảo AI: *"Đọc `docs/HANDOFF.md` rồi tiếp tục"*.
> Đọc kèm: [REBUILD.md](../REBUILD.md) (lộ trình chi tiết), [docs/design/01_AGENT_DCIS.md](design/01_AGENT_DCIS.md),
> [docs/design/02_ML_DL.md](design/02_ML_DL.md).

## 1. Mục tiêu

Xây lại từ đầu phần AI của dự án đồ án (môn LTHTTM) thành **DCIS — Diabetes Clinical Intelligence System**, kiến trúc hybrid:

- **LLM + LangGraph agents**: hiểu, suy luận, hỏi thêm, giải thích (Orchestrator, Clinical Interview, 4 agent chuyên môn,
  Clinical Verifier, Safety Gate).
- **ML/DL tự huấn luyện**: agent gọi như công cụ (`PredictiveTool`) — dự đoán nguy cơ, bất thường, dự báo đường huyết.
- **Knowledge + Rules**: RAG/KG kiểm duyệt, luật y khoa có phiên bản, công cụ tính toán tất định.

Vai trò AI trợ lý: code nhanh + hướng dẫn; người dùng ra quyết định và phải hiểu code để bảo vệ đồ án.

## 2. Trạng thái Git

- Nhánh làm việc: **`feature/dcis-rebuild`** (tách từ `develop` @ `81e989e`). **Đã push lên origin 23/11/2026, chưa mở PR.**
- Commit trên nhánh:
  1. `95374ce` — bỏ phần AI cũ, giữ hạ tầng web, khung giao diện mới.
  2. `05d9571` — thiết kế hybrid LLM + ML/DL, chốt phục vụ cả hai nhóm.
  3. `995d7d8` — Bước 1: ClinicalState + công cụ lâm sàng tất định.
  4. `2755b87` — HANDOFF.
  5. Bước 2 — mô hình nguy cơ T2D 5 năm (survival) + `PredictiveTool` (`06ab6df`).
  6. Bước 2 bổ sung — Kaggle, mô hình Trung Quốc 3 năm (`f80ad7f`, `ef96899`, `3ee4e39`).
  7. Bước 3 — Safety Gate/Triage (`40c38c8`).
  8. Bước 4 — trích xuất, Orchestrator, LLM (`b9f7e60`).
  9. Bước 5 — Clinical Interview (`f18b409`).
  10. Bước 6 — Knowledge Engine (`373bcb2`).
  11. Bước 7 — agent chuyên môn (`2effcdd`).
  12. Bước 8 — Clinical Verifier (`bc891f3`).
  13. Bước 9 — Patient Memory & Monitoring (`6cf42d6`).
  14. Bước 11 — bộ đánh giá tổng (`9afa180`).
  15. Bước 10 — dự báo CGM LSTM/TCN (xem `git log`).
- **Stash trên `develop`**: `stash@{0}` chứa 4 file đang sửa dở trước đó (`backend/app/rag.py`,
  `backend/tests/test_refresh_web.py`, `frontend/src/AssistantBubble.tsx`, `frontend/src/SourceGroups.tsx`).
  Lấy lại: `git checkout develop && git stash pop`.
- Phiên bản cũ (RAG + Neo4j + mô hình phân loại + RL + báo cáo) vẫn nguyên trên `develop`.
- ⚠️ `IMG_7908.jpeg` đang được Git theo dõi và có toạ độ GPS trong EXIF — cân nhắc gỡ trước khi push công khai.

## 3. Quyết định đã chốt

| Quyết định | Nội dung |
|---|---|
| Phạm vi web | Giữ hạ tầng web (FastAPI, stream NDJSON, React/Vite, Docker, tunnel); bỏ toàn bộ AI cũ |
| Trích dẫn | Không hiển thị trích dẫn trong câu trả lời; nguồn lưu nội bộ (trace/audit) |
| Đối tượng | **Phục vụ cả hai nhóm**: luồng A (nguy cơ — chưa mắc/tiền ĐTĐ/chưa rõ) và luồng B (theo dõi — đã mắc) |
| Trạng thái bệnh | `diabetes_status` bắt buộc có `status_source` (`confirmed`/`self_reported`/`inferred`); suy đoán của AI không bao giờ thành `confirmed` |
| Ngưỡng chẩn đoán | Người chưa chẩn đoán có chỉ số ở ngưỡng chẩn đoán → không chạy mô hình nguy cơ, khuyên xét nghiệm xác nhận |
| Thuốc | Treatment Agent được **giải thích** thuốc; không kê đơn, không chỉnh liều |
| Mô hình nguy cơ (17/11) | **Survival**: Cox PH vs XGBoost `survival:cox`, nguy cơ 5 năm (Breslow); chọn theo IPA; LR mốc 5 năm chỉ so sánh |
| Cách làm Bước 2 (17/11) | AI viết toàn bộ pipeline (người dùng bảo "làm theo kế hoạch"); người dùng đọc `ml/risk/README.md` để bảo vệ |
| Dữ liệu mô hình nguy cơ (22/11) | Thêm cohort **Rich Healthcare (Trung Quốc, 211 nghìn người, Dryad CC0)** → `t2d_risk_3y_cn` (mặc định); giữ `t2d_risk_5y` (NAGALA) cho người có HbA1c; kiểm định ngoài TQ→NAGALA |
| Nơi huấn luyện (22/11) | Kaggle (kernel `dcis-risk-models`), notebook chỉ gọi `ml/`; artifact `t2d_risk_3y_cn` lấy từ Kaggle |
| Safety Gate (22/11) | Luật YAML có phiên bản + nguồn; số 20–60 không đơn vị → emergency + hỏi đơn vị; câu hỏi chung/sự kiện đã qua → banner có điều kiện, không dừng luồng; bộ mù do agent khác viết, chỉ báo cáo lần chạy đầu |
| Suy luận ML trong API | Python thuần từ `model.json` (Cox: hệ số; XGBoost: cây trích ra + TreeSHAP tự viết) — image API không cần xgboost |

## 4. Quyết định đã chốt 22/11 (trước Bước 4)

| Câu hỏi | Chốt |
|---|---|
| LLM | **Local, Ollama**. Model `qwen3:4b-instruct` (máy M1 Pro 16 GB; người dùng chọn không tải qwen2.5:14b). Đổi bằng `DCIS_LLM_MODEL` |
| Database | **PostgreSQL + pgvector** (service `db` trong docker-compose; bảng thêm ở Bước 6/9) |
| Dữ liệu bệnh nhân | **Chỉ demo/giả lập** — không đăng nhập, không dữ liệu thật |
| CGM | Khảo sát xong: [docs/CGM_DATASETS.md](CGM_DATASETS.md) — đề xuất ShanghaiT1DM/T2DM (CC BY 4.0) + một bộ T1D 5 phút; **hỏi trước khi tải** |

## 5. Code hiện có trên nhánh

```
backend/app/main.py        FastAPI: CORS, security headers, rate limit, /api/health, /api/chat/stream (NDJSON)
backend/app/engine.py      ChatEngine (interface cắm AI) + PlaceholderEngine (trả lời cố định)
backend/app/limiter.py     rate limit in-memory
backend/clinical/state.py  ClinicalState, PatientContext, Observation, Triage, pathway_for()
backend/clinical/tools/
  units.py      glucose mg/dL↔mmol/L (18.016), infer_glucose_unit (certain/likely/ambiguous), HbA1c %↔mmol/mol, eAG
  glycemia.py   screening_category (ngưỡng ADA, luồng A), classify_reading + hypoglycemia_level (luồng B), gợi ý ceton
  kidney.py     eGFR CKD-EPI 2021, gfr_category (G1–G5), albuminuria_category (A1–A3)
  cgm.py        glucose_metrics (TIR/TBR/TAR/GMI/CV, đủ dữ liệu CGM ≥14 ngày & ≥70%), daily_trend, window_exceedance
backend/clinical/predictive/
  base.py       Prediction, Explanation, PredictionError, PredictiveTool (Protocol)
  risk.py       T2DRiskTool: chuẩn hoá đơn vị, chọn biến thể full/core, chặn ngưỡng chẩn đoán/ngoài miền/sai nhóm,
                độ tin cậy, khoảng tin cậy (Cox), top-5 giải thích; get_risk_tool(name), pick_risk_tool(inputs)
  trees.py      suy luận cây gradient boosting + TreeSHAP bằng Python thuần
ml/common/      split.py (chia theo người), survival_metrics.py (IPCW), model_card.py
ml/risk/        nagala.py, features.py, models.py, train.py, README.md (kết quả + giới hạn)
ml/tests/       kiểm chứng chỉ số với lifelines/sklearn, parity TreeSHAP với xgboost
artifacts/t2d_risk_5y/1.0.0/  model.json, model_card.json, metrics.json, calibration.png (được commit; Docker copy)
kaggle/         risk_model.ipynb (sinh bằng make_notebook.py; DCIS_MODEL chọn mô hình), run_on_kaggle.py (kernel script),
                push.py (build/push/status/fetch), README.md. Trên Kaggle (riêng tư, tài khoản handq2212): dataset
                dcis-ml-code, nagala-cohort, rich-healthcare-cohort; kernel dcis-risk-models (kernel cũ dcis-t2d-risk-5y bỏ).
                Bản đã chạy (có output): notebooks/kaggle_runs/<mô hình>_kaggle_run.ipynb
ml/risk/        + configs.py (RiskConfig từng mô hình), rich_healthcare.py (đọc cohort TQ)
artifacts/t2d_risk_3y_cn/1.0.0/  mô hình TQ (XGBoost cả core và full), huấn luyện trên Kaggle
backend/clinical/safety/   Bước 3: rules/triage.yaml (32 luật, nguồn), triage.py (bộ chạy), text.py (so khớp tiếng Việt),
                           extract.py (trích số), gate.py (SafetyGateEngine — get_engine() đã bọc), README.md (kết quả)
eval/safety/               cases_dev.yaml (93), cases_holdout.yaml (60), cases_holdout2.yaml (70), run.py (chấm điểm),
                           llm_layer.py (đo riêng lớp an toàn LLM — cần Ollama)
backend/clinical/          Bước 4 (README.md): llm.py (Ollama/NoLLM/ScriptedLLM), extract/parser.py (parser nhiều lượt),
                           understand.py (ý định + cấp cứu lớp 2), orchestrator.py (chính sách tất định), composer.py,
                           guard.py (kiểm số), graph.py (ClinicalEngine — LangGraph). get_engine() = SafetyGate(Clinical)
                           Bước 5: interview.py (slot, giá trị thông tin, trí nhớ "đã hỏi/không biết")
eval/interview/            cases_dev.yaml (31), cases_holdout.yaml (40, bộ mù — ĐÃ dùng để chỉnh), run.py (người dùng giả lập)
backend/clinical/knowledge/ Bước 6 (README.md): corpus.yaml (54 tài liệu), graph.yaml, search.py (BM25 + vector + RRF),
                           ingest.py (→ pgvector + index/*.npz), graph.py
eval/knowledge/            questions_dev.yaml (60), questions_holdout.yaml (80, bộ mù — đã chạy 1 lần), run.py (recall@k)
backend/clinical/agents.py Bước 7: kích hoạt agent, dose_request, data_summary, graph_notes
eval/agents/               dose_dev (20), dose_holdout (60, đã dùng chỉnh), dose_holdout2 (80, đã chạy 1 lần), run.py
backend/clinical/verifier.py Bước 8: check_sentence (luật), llm_check, check_answer; DCIS_VERIFIER_LLM=off để tắt lớp LLM
eval/verifier/             cases_dev (24), cases_holdout (120, bộ mù — đã chạy 1 lần), run.py [--llm]
backend/clinical/memory/   Bước 9 (README.md): schema.sql, store.py (Pg + bộ nhớ), link.py (nối chat), demo.py (giả lập)
backend/clinical/monitoring.py  thống kê, xu hướng, mẫu lặp lại, Isolation Forest
backend/app/patients.py    API /api/patients (hồ sơ, đồng ý, chỉ số, thuốc, theo dõi, audit, export, xoá)
frontend/src/pages/        Profile.tsx, Tracking.tsx (thật), patient.ts (API); Placeholder.tsx đã bỏ
eval/monitoring/run.py     phát hiện bất thường trên chuỗi giả lập (IF vs z-score)
eval/clinical/             Bước 11: cases_dev (12), cases_holdout (72, 6 nhóm — đã dùng), run.py (đầu-cuối, LLM thật)
ml/forecast/               Bước 10 (README.md): data.py (Shanghai, chia theo bệnh nhân), baselines.py, nets.py (LSTM/TCN),
                           metrics.py (Clarke/Parkes theo ega), train.py → artifacts/glucose_forecast/1.0.0
backend/clinical/predictive/forecast.py  suy luận numpy + điều kiện CGM liên tục; API /api/patients/{id}/forecast
eval/report.py             báo cáo phát hành (phần tất định) + cổng chặn; eval/README.md = mục lục mọi bộ đánh giá
backend/db/init.sql        bật extension vector cho Postgres
backend/tests/             test_api.py + clinical/ — xem `pytest` (conftest tắt LLM thật)
frontend/src/              main.tsx (shell + hash router), useChat.ts, stream.ts, api.ts,
                           pages/{Chat,About,Placeholder}.tsx, style.css (light/dark)
frontend/tests/stream.test.ts  (5 test pass)
```

**Giao thức stream v1** (`POST /api/chat/stream`, mỗi dòng một JSON): `delta{text}`, `emergency{text}` (banner đỏ),
`clarify{questions[]}` (chip trả lời nhanh), `done{trace[], disclaimer}`, `error{message}`. `done`/`error` luôn cuối, đúng 1 lần.
Thay engine thật: sửa `get_engine()` trong `backend/app/engine.py`.

Trang web: Trò chuyện, Hồ sơ, Theo dõi (thật, Bước 9), Giới thiệu.
Dự kiến thêm trang **Đánh giá nguy cơ** cho luồng A.

## 6. Phát hiện về dữ liệu

**Rich Healthcare (TQ)** — `data/raw/rich_healthcare/rc_health_care_20180820.xlsx` (gitignore; tải lại: lệnh trong
`ml/risk/README.md`). Cột "censor of diabetes" là cờ MẮC bệnh; không có HbA1c; HDL/LDL/AST/thuốc lá/rượu thiếu 44–72%;
theo dõi 2–7,6 năm → mốc 3 năm; nhóm FPG 110–125 chiếm 58% ca mắc ở test và bị dự đoán thấp (17% vs 22%).
Kết quả: test C 0,923–0,925, AUC3 0,936–0,937, E/O 1,00; kiểm định ngoài NAGALA C 0,86, E/O 0,83–1,02.

### NAGALA

File: `data/raw/nagala/nagala.xlsx` (gitignore, có trên máy). 15.464 người × 31 cột, mỗi người 1 dòng.

- **373 ca mắc mới (2,4%)** — mất cân bằng mạnh.
- **Theo dõi không đều**: 0,45–12,96 năm (trung vị 5,39). Nhãn 0 với theo dõi ngắn = **bị kiểm duyệt (censored)**, không phải âm tính
  → bài toán đúng là survival.
- Mốc 5 năm cố định: 161 ca mắc / 8.345 âm tính chắc chắn / 6.958 bị kiểm duyệt trước 5 năm.
  Mốc 3 năm: 101 / 10.998 / 4.365.
- Đầu vào baseline: **FPG 51–109 mg/dL, HbA1c 3,7–6,4%** (nghiên cứu đã loại FPG ≥ 110 và ĐTĐ baseline)
  → miền hợp lệ của mô hình; Verifier phải chặn đầu vào ngoài miền.
- Cột giới tính: tiêu đề ghi "1:Men, 2:Women" nhưng giá trị là 0/1; đối chiếu cột cờ vòng eo → **1 = nam, 0 = nữ**.
- Cột `Obesity phenotype 1-8` có giá trị 111 → lỗi, bỏ. Vòng eo min 36,9 cm → ngoại lai cần xử lý.
- Cột trùng thông tin (mg/dL và mmol/L của HDL, TC, TG, FPG; HbA1c % và mmol/mol) → chỉ giữ một.
- Dân số Nhật, khám sức khỏe định kỳ (Gifu) → ghi giới hạn khi áp cho người Việt.
- Dữ liệu thô khác trên máy: BRFSS 2015–2023, NHANES nhiều chu kỳ, UCI symptoms, assignment02 (nhãn cắt ngang/tự khai —
  chỉ dùng so sánh, không phải dự báo mắc mới).

## 7. Môi trường

- Venv: `.venv` (Python **3.15.2**), đã có: scikit-learn 1.9.1, pandas 2.3.3, torch 2.15.0, openpyxl, xlrd 2.0.2.
  ⚠️ `pandas.read_excel` segfault trên 3.15 khi chuyển cột thời gian → `ml/forecast/data.py` đọc bằng openpyxl/xlrd.
  ⚠️ xgboost + torch trong cùng tiến trình (pytest) segfault do OpenMP → test torch đặt `torch.set_num_threads(1)`.
- Đã cài thêm: `xgboost 3.4.1`, `lifelines 0.30.3`, `shap 0.54.1`; macOS cần `brew install libomp` (đã cài).
  **Không** cài được `scikit-survival` trên 3.15 → chỉ số IPCW tự viết trong `ml/common/survival_metrics.py`.
- Docker image API dùng Python 3.11, chỉ `requirements.txt`; thư viện train ở `requirements-ml.txt`.
- Lệnh kiểm tra: `python -m pytest ml/tests backend/tests -q`; `python -m eval.safety.run`; `python -m eval.interview.run`;
  `cd frontend && npm test && npm run build`.
- `requirements.txt` thêm `pyyaml`, `langgraph`, `numpy`, `psycopg[binary]`. Postgres: `docker compose up -d db`
  (pgvector 0.8.7, cổng 5433); nạp kho: `python -m backend.clinical.knowledge.ingest`. Ollama 0.40 trên máy (`ollama list`); Docker gọi Ollama qua `host.docker.internal`.
- Huấn luyện lại: `python -m ml.risk.train` (~1–2 phút, tái lập với seed 42).
- Kaggle CLI 2.2.5 trong `.venv`, token ở `~/.kaggle/access_token`. Đẩy lên Kaggle: `python kaggle/push.py push` (xem `kaggle/README.md`).

## 8. Cập nhật 23/11/2026 (Đã hoàn thành toàn bộ 5 Tasks từ docs/PROMPT_FOR_AI.md)

1. **Task 1: Trang Đánh giá nguy cơ (Luồng A)**: Đã tạo `frontend/src/pages/RiskAssessment.tsx`, `frontend/src/risk.ts`, endpoint `POST /api/risk/evaluate` ([backend/app/risk.py](backend/app/risk.py)), vẽ biểu đồ phân tích SHAP và tính nguy cơ 3–5 năm tự động.
2. **Task 2: Tải lên dữ liệu CGM**: Đã viết hàm `parse_cgm_file` (hỗ trợ Libre, Dexcom, generic CSV/Excel) trong [backend/clinical/tools/cgm.py](backend/clinical/tools/cgm.py), endpoint `POST /api/patients/{pid}/cgm/upload`, tích hợp nút upload và tính chỉ số TIR/GMI trên [frontend/src/pages/Tracking.tsx](frontend/src/pages/Tracking.tsx).
3. **Task 3: Asymmetric Loss cho CGM Forecast**: Đã tạo `AsymmetricMSELoss` trong [ml/forecast/nets.py](ml/forecast/nets.py), huấn luyện phạt nặng khi ước tính cao hơn thực tế ở vùng hạ đường huyết (< 70 mg/dL).
4. **Task 4: Hiệu chỉnh phân nhóm FPG 110–125 mg/dL**: Đã tích hợp `subgroup_calibration` trong [backend/clinical/predictive/risk.py](backend/clinical/predictive/risk.py) và artifact model TQ để đưa tỷ lệ E/O về sát 1.00.
5. **Task 5: Dọn dẹp & Phát hành**: Gỡ bỏ file ảnh GPS `IMG_7908.jpeg`, sửa lỗi Ruff linting đạt 100% sạch, sinh [RELEASE_REPORT.md](../RELEASE_REPORT.md), toàn bộ 318 tests passed.

## 9. Lưu ý khi làm việc với người dùng

- Giao tiếp tiếng Việt.
- Commit nhỏ trên nhánh feature, kèm test; không push khi chưa được yêu cầu.
- Giá trị tham chiếu y khoa trong test phải tính từ công thức/nguồn, không viết theo trí nhớ (đã từng sai 3 test eGFR/HbA1c vì vậy).
- Phân biệt rõ dự đoán nguy cơ ≠ chẩn đoán; tương quan ≠ nguyên nhân.
