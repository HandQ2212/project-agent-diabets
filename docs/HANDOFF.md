# HANDOFF — Bối cảnh để tiếp tục ở phiên chat khác

> Cập nhật: 16/11/2026. Mở phiên mới, bảo AI: *"Đọc `docs/HANDOFF.md` rồi tiếp tục"*.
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

- Nhánh làm việc: **`feature/dcis-rebuild`** (tách từ `develop` @ `81e989e`). **Chưa push.**
- Commit trên nhánh:
  1. `95374ce` — bỏ phần AI cũ, giữ hạ tầng web, khung giao diện mới.
  2. `05d9571` — thiết kế hybrid LLM + ML/DL, chốt phục vụ cả hai nhóm.
  3. `995d7d8` — Bước 1: ClinicalState + công cụ lâm sàng tất định.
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

## 4. Quyết định CÒN MỞ (hỏi người dùng trước khi làm tiếp)

1. **Bước 2 — hướng mô hình nguy cơ**: AI đề xuất **survival** (Cox PH bằng `lifelines` làm baseline → XGBoost
   `survival:cox`), xuất nguy cơ mắc T2D trong 5 năm; LR mốc 5 năm cố định chỉ làm so sánh phụ. *Chờ đồng ý.*
2. **Cách làm Bước 2**: AI viết toàn bộ pipeline, hay AI viết khung + người dùng tự làm train/đánh giá trong notebook?
3. **LLM**: local (Ollama, ≥14B) hay API? Nếu API: chính sách gửi dữ liệu sức khỏe ra ngoài.
4. **Database**: đề xuất PostgreSQL + pgvector (chưa thêm vào compose).
5. **Dữ liệu bệnh nhân**: chỉ demo/giả lập hay dữ liệu thật (cần đăng nhập, đồng ý, mã hóa).
6. **Dữ liệu CGM cho DL forecasting**: chưa có; ứng viên Shanghai T1DM/T2DM CGM, OhioT1DM (cần DUA) — phải kiểm tra giấy phép.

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
backend/tests/             test_api.py (11) + clinical/ (85) — 96 test pass
frontend/src/              main.tsx (shell + hash router), useChat.ts, stream.ts, api.ts,
                           pages/{Chat,About,Placeholder}.tsx, style.css (light/dark)
frontend/tests/stream.test.ts  (5 test pass)
```

**Giao thức stream v1** (`POST /api/chat/stream`, mỗi dòng một JSON): `delta{text}`, `emergency{text}` (banner đỏ),
`clarify{questions[]}` (chip trả lời nhanh), `done{trace[], disclaimer}`, `error{message}`. `done`/`error` luôn cuối, đúng 1 lần.
Thay engine thật: sửa `get_engine()` trong `backend/app/engine.py`.

Trang web: Trò chuyện (hoạt động với placeholder), Hồ sơ & Theo dõi (trang khung, chưa có chức năng), Giới thiệu.
Dự kiến thêm trang **Đánh giá nguy cơ** cho luồng A.

## 6. Phát hiện về dữ liệu NAGALA (cho Bước 2)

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

- Venv: `.venv` (Python **3.15.2**), đã có: scikit-learn 1.9.1, pandas 2.3.3, torch 2.15.0, openpyxl.
- Cài được (đã dry-run): `xgboost`, `lightgbm`, `lifelines`, `shap`. **Không** cài được `scikit-survival` trên 3.15.
- Docker image API dùng Python 3.11 (chỉ hạ tầng web). Dự kiến tách `requirements-ml.txt` cho thư viện train.
- Lệnh kiểm tra: `python -m pytest backend/tests -q`; `cd frontend && npm test && npm run build`.

## 8. Việc tiếp theo

1. Hỏi người dùng 2 quyết định mở đầu tiên ở mục 4, rồi làm **Bước 2 — ML Risk Prediction** theo REBUILD.md:
   `ml/common/` (đọc dữ liệu, chia tập theo người, đánh giá, calibration, model card) → `ml/risk/` (NAGALA) →
   artifact + model card → `backend/clinical/predictive/{base,risk}.py` cài `PredictiveTool` (có `eligible_statuses`,
   kiểm tra miền đầu vào) + test.
2. Sau đó: Bước 3 Safety Gate/Triage (luật YAML có phiên bản, ≥50 ca test, bỏ sót cấp cứu = 0).

## 9. Lưu ý khi làm việc với người dùng

- Giao tiếp tiếng Việt.
- Commit nhỏ trên nhánh feature, kèm test; không push khi chưa được yêu cầu.
- Giá trị tham chiếu y khoa trong test phải tính từ công thức/nguồn, không viết theo trí nhớ (đã từng sai 3 test eGFR/HbA1c vì vậy).
- Phân biệt rõ dự đoán nguy cơ ≠ chẩn đoán; tương quan ≠ nguyên nhân.
