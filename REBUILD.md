# REBUILD — Xây lại phần AI theo thiết kế DCIS

Nhánh `feature/dcis-rebuild` tách từ `develop` (commit `81e989e`). Mục tiêu: **giữ hạ tầng web, bỏ toàn bộ phần AI cũ**
để xây lại từ đầu theo thiết kế *Diabetes Clinical Intelligence System* — một **Hybrid Clinical AI System** gồm ba loại trí tuệ:

| Loại | Thành phần | Vai trò |
|---|---|---|
| Reasoning Intelligence | LLM + LangGraph agents | Hiểu, suy luận, hỏi thêm, giải thích |
| Predictive Intelligence | Mô hình ML/DL tự huấn luyện | Dự đoán nguy cơ, xu hướng, bất thường — **agent gọi như công cụ** |
| Clinical Intelligence | Knowledge (RAG/KG) + Rule engine | Cung cấp kiến thức, kiểm tra giới hạn an toàn |

Bối cảnh để tiếp tục ở phiên chat khác: [docs/HANDOFF.md](docs/HANDOFF.md).

Tài liệu thiết kế:
- [docs/design/01_AGENT_DCIS.md](docs/design/01_AGENT_DCIS.md) — kiến trúc agent, clinical reasoning loop, memory, safety.
- [docs/design/02_ML_DL.md](docs/design/02_ML_DL.md) — lớp ML/DL (bản sao của [BIG_UPDATE.md](BIG_UPDATE.md) hiện tại).

Hiện hệ thống chạy được end-to-end với một **engine giả lập** (`PlaceholderEngine`): giao diện, API, stream và test đều
hoạt động; câu trả lời là thông báo cố định. Phần AI sẽ được cắm vào qua một interface duy nhất (mục 3).

---

## 1. Đã giữ / đã bỏ

### Giữ lại (hạ tầng web)

| Thành phần | File | Ghi chú |
|---|---|---|
| FastAPI app, CORS, security headers | `backend/app/main.py` | Viết gọn lại, không còn import ML/RAG |
| Rate limiter | `backend/app/limiter.py` | Giữ nguyên |
| Stream NDJSON + đóng generator khi client ngắt | `backend/app/main.py` (`stream_events`, `_closing`) | Giao thức mở rộng thêm `clarify`, `emergency` |
| Bộ đọc NDJSON phía client | `frontend/src/stream.ts` | Thêm sự kiện mới, vẫn bỏ qua `type` lạ |
| Xử lý lỗi thân thiện tiếng Việt | `frontend/src/api.ts` | Rút gọn, thêm lỗi 429 |
| React + Vite + TypeScript, nginx, Docker | `frontend/*`, `Dockerfile`, `docker-compose*.yml` | Compose chỉ còn `api` + `web` |
| Cloudflare tunnel overlay | `docker-compose.tunnel.yml` | Giữ nguyên |

### Thiết kế lại

- **Frontend**: bỏ `main.tsx` 750 dòng gắn chặt với RAG/trích dẫn/form dự đoán; thay bằng khung 4 trang
  (`Trò chuyện`, `Hồ sơ`, `Theo dõi`, `Giới thiệu`), router theo hash, có dark mode.
  - Chat hỗ trợ sẵn: stream, dừng, thử lại, **banner cấp cứu** (`emergency`), **chip trả lời nhanh** (`clarify`),
    xem các bước xử lý (`trace`). Không còn hiển thị trích dẫn (theo BIG_UPDATE §Response).
  - `Hồ sơ`, `Theo dõi`: trang khung mô tả tính năng giai đoạn 2, **chưa có chức năng**.
- **Backend**: thêm `backend/app/engine.py` — interface `ChatEngine` tách web khỏi AI.

### Đã bỏ (vẫn còn nguyên trên `develop`)

| Nhóm | Đường dẫn |
|---|---|
| Agent/Rule/RAG/Knowledge graph/Number guard cũ | `backend/app/{agents,rag,knowledge_graph,number_guard,diacritics,sentence_split,nhanes15,about,publishers,history}.py` |
| Huấn luyện ML, RL, nạp tri thức | `ml/`, `notebooks/`, `artifacts/` |
| Kho tri thức, bộ câu hỏi đánh giá | `knowledge/` |
| Endpoint cũ | `/api/predict`, `/api/learning`, `/api/about`, `/api/chat` (không stream) |
| Test cũ (RAG, guard, graph...) | `backend/tests/*`, `frontend/tests/{format,trace}.test.ts` |
| Tài liệu, báo cáo đồ án cũ | `docs/`, `bao_cao_project/`, `ANTIGRAVITY_TASKS.md` |
| Dịch vụ MySQL, Neo4j trong compose | `docker-compose.yml` |

Lấy lại một file từ `develop` khi cần tham khảo/tái sử dụng, ví dụ kho tri thức curated:

```sh
git checkout develop -- knowledge/sources_v2.json
```

> Những thứ đáng cân nhắc tái sử dụng: `knowledge/sources_v2.json` (đoạn tri thức tiếng Việt đã soạn),
> `knowledge/graph_entities.json`, ý tưởng `number_guard.py` (kiểm số không có căn cứ) cho Clinical Verifier,
> `knowledge/answer_regression.json` làm nguyên liệu cho bộ đánh giá, `docs/DATA.md` và
> `docs/DATASET_RESEARCH_2026-11.md` (phân tích các bộ dữ liệu đã tải), notebook `10_NAGALA_Du_Bao_Mac_Moi.ipynb`.
>
> **Dữ liệu thô vẫn còn trên máy** trong `data/raw/` (gitignore, không bị xóa): BRFSS 2015–2023, NHANES (nhiều chu kỳ),
> NAGALA, UCI symptoms, assignment02.

---

## 2. Cấu trúc hiện tại

```
backend/
  app/
    main.py        # FastAPI: middleware, /api/health, /api/chat/stream
    engine.py      # ChatEngine (interface) + PlaceholderEngine + get_engine()
    limiter.py     # rate limit in-memory
  tests/test_api.py
frontend/
  src/
    main.tsx       # shell + router + health
    useChat.ts     # hook gửi câu hỏi, đọc stream
    stream.ts      # parser NDJSON
    api.ts         # lỗi → thông điệp tiếng Việt
    pages/         # Chat, About, Placeholder (Hồ sơ, Theo dõi)
    style.css      # design tokens, light/dark
  tests/stream.test.ts
```

## 3. Cắm phần AI vào: interface `ChatEngine`

Web không biết gì về LLM. Mọi bộ não chỉ cần cài:

```python
class ChatEngine(Protocol):
    name: str
    def ready(self) -> bool: ...
    def stream(self, turn: ChatTurn) -> Iterator[EngineEvent]: ...   # phải kết thúc bằng đúng 1 'done'
```

`ChatTurn` gồm `question`, `history` (≤10 lượt), `session_id` (dành cho Working/Patient Memory).
Khi engine thật sẵn sàng, sửa `get_engine()` trong `backend/app/engine.py`. Test thay engine qua
`app.dependency_overrides[get_engine]` (xem `FakeEngine` trong `backend/tests/test_api.py`).

### Giao thức stream v1 (`POST /api/chat/stream`, `application/x-ndjson`)

Mỗi dòng một JSON:

| `type` | Trường | UI xử lý |
|---|---|---|
| `delta` | `text` | Nối vào câu trả lời |
| `emergency` | `text` | Banner đỏ "Cần hỗ trợ khẩn cấp" phía trên câu trả lời |
| `clarify` | `questions: string[]` | Nút trả lời nhanh, bấm là gửi |
| `done` | `trace: string[]`, `disclaimer` | Kết thúc lượt; trace hiện trong "Các bước xử lý" |
| `error` | `message` | Do server phát khi engine ném lỗi hoặc thiếu `done`; UI hiện thông điệp tiếng Việt |

Quy tắc: `done` hoặc `error` luôn là sự kiện cuối, đúng một lần. Thêm loại sự kiện mới không làm hỏng client cũ
(client bỏ qua `type` lạ) — nhớ thêm vào `stream.ts` + `useChat.ts` khi muốn UI dùng nó.

---

## 4. Lớp Predictive (ML/DL): mô hình là công cụ của agent

Nguyên tắc từ thiết kế: **agent không tự nghĩ ra kết quả dự đoán** — nó gọi mô hình đã huấn luyện, nhận kết quả có cấu trúc,
rồi diễn giải trong ngữ cảnh bệnh nhân. Mô hình không phải agent và không chạy liên tục.

### Hợp đồng chung cho mọi mô hình (đề xuất)

```python
class PredictiveTool(Protocol):
    name: str                    # "t2d_risk_5y", "glucose_forecast_60m", "glucose_anomaly"...
    version: str                 # khớp model card trong registry
    def validate(self, inputs: dict) -> list[str]: ...          # thiếu/sai đơn vị → danh sách lỗi, KHÔNG đoán
    def predict(self, inputs: dict) -> Prediction: ...

class Prediction(BaseModel):
    value: float | list[float]   # điểm nguy cơ đã hiệu chỉnh, hoặc chuỗi dự báo
    interval: tuple | None       # khoảng tin cậy/dự báo nếu có
    confidence: str              # "low" | "medium" | "high" — gồm cả out-of-distribution
    explanations: list[dict]     # top yếu tố (SHAP) cho mô hình tabular
    model: str; version: str     # lưu vết phiên bản tạo ra dự đoán (audit)
    intended_use: str            # vd "nguy cơ mắc T2D trong 5 năm ở người CHƯA mắc" — Verifier kiểm khớp ngữ cảnh
```

Clinical Verifier kiểm: đầu vào nằm trong miền dữ liệu huấn luyện, `intended_use` khớp người dùng (vd. không chạy mô hình
nguy cơ mắc mới cho người đã mắc), câu trả lời không biến "nguy cơ" thành "chẩn đoán", không biến tương quan thành nguyên nhân.

### Hai pipeline tách biệt

- **Offline (training)** — `ml/`: dữ liệu → kiểm tra chất lượng → feature → chia theo **bệnh nhân/thời gian**
  (chống leakage) → train → đánh giá (discrimination + **calibration** + theo phân nhóm) → external validation nếu có
  → xuất artifact + **model card** (`artifacts/<model>/<version>/{model.*, model_card.json, metrics.json}`).
- **Online (inference)** — `backend/clinical/predictive/`: nạp artifact đã duyệt, validate đầu vào, trả `Prediction`.
  Không train trong lúc phục vụ.

### Các mô hình ứng viên và dữ liệu

| Mô hình | Thuật toán | Dữ liệu khả dụng | Ghi chú |
|---|---|---|---|
| **Nguy cơ mắc T2D mới trong N năm** | Logistic Regression (baseline), XGBoost/LightGBM | **NAGALA** (đã có, cohort theo dõi → nhãn mắc mới thật) | Phù hợp nhất với "dự đoán kết cục rõ ràng". Dân số Nhật, cần ghi giới hạn khi áp cho người Việt |
| Phân loại đã/chưa được chẩn đoán (cắt ngang) | LR, XGBoost | BRFSS 2015–2023, NHANES (đã có) | Nhãn tự khai, **không phải** dự báo mắc mới — chỉ dùng cho nghiên cứu/so sánh |
| Dự báo đường huyết 30–60 phút | LSTM, TCN (DL, PyTorch) | **Chưa có** — cần bộ CGM công khai (vd. Shanghai T1DM/T2DM CGM, OhioT1DM cần ký DUA) — kiểm tra giấy phép | Đánh giá riêng khả năng bắt hạ đường huyết, không chỉ RMSE |
| Phát hiện bất thường chuỗi đường huyết | Isolation Forest, Autoencoder | Như trên, hoặc dữ liệu tự ghi của bệnh nhân demo | Cần cho Patient Monitoring |
| Nguy cơ biến chứng | XGBoost, survival models | Chưa có dữ liệu phù hợp | Để sau |
| Ảnh võng mạc | CNN/ViT | Bộ ảnh công khai (APTOS, EyePACS...) | Ngoài phạm vi chính; chỉ làm nếu dư thời gian |
| NLP trích xuất (intent, chỉ số + đơn vị) | Fine-tune PhoBERT/ViT5 hoặc LLM structured output | Tự tạo + gán nhãn | Phục vụ Orchestrator |

Stack bổ sung: `scikit-learn`, `xgboost`/`lightgbm`, `torch`, `shap`, `pandas`; MLflow để theo dõi thí nghiệm (tùy chọn);
ONNX/Triton, Evidently, TimescaleDB, Prefect/Airflow **chỉ khi cần** — không thêm từ đầu.

---

## 5. Lộ trình xây phần AI

Thứ tự ưu tiên: **phần tất định và có test trước, LLM sau**; ML đi song song vì độc lập với LLM.
Mỗi bước có tiêu chí "xong" kiểm chứng được.

### Bước 0 — Quyết định nền tảng (cần chốt trước khi code)

- [x] **Đối tượng: phục vụ CẢ HAI nhóm** (chốt 16/11/2026). Hệ quả thiết kế:
  - `ClinicalState.patient_context.diabetes_status` ∈ `unknown | no_diabetes | prediabetes | type1 | type2 |
    gestational | other`, kèm `status_source` (`confirmed` | `self_reported` | `inferred`). Trạng thái do AI suy ra
    **không bao giờ** thành `confirmed`.
  - Orchestrator chọn **luồng** theo trạng thái:
    - **Luồng A — Nguy cơ** (`unknown`, `no_diabetes`, `prediabetes`): sàng lọc theo ngưỡng chẩn đoán, gọi mô hình
      nguy cơ mắc mới, tư vấn lối sống, khuyên xét nghiệm khi cần.
    - **Luồng B — Theo dõi** (`type1`, `type2`, `gestational`, `other`): phân tích đường huyết/HbA1c, xu hướng,
      bất thường, dự báo (nếu có CGM), giải thích thuốc, biến chứng.
    - `unknown` + câu hỏi phụ thuộc trạng thái → Clinical Interview hỏi "Bạn đã được chẩn đoán đái tháo đường chưa?" trước.
  - Chỉ số đã ở **ngưỡng chẩn đoán** (vd. HbA1c ≥ 6,5%) ở người chưa chẩn đoán → **không** chạy mô hình nguy cơ;
    trả lời "cần xét nghiệm xác nhận với bác sĩ" (công cụ tất định `screening_category`).
  - Mỗi `PredictiveTool` khai báo `eligible_statuses`; Verifier chặn khi gọi sai nhóm.
  - Web: thêm trang **Đánh giá nguy cơ** (luồng A) bên cạnh **Theo dõi** (luồng B).
- [x] **LLM**: local Ollama, `qwen3:4b-instruct` (chốt 22/11).
- [x] **Database**: PostgreSQL + pgvector (chốt 22/11, đã thêm vào compose).
- [x] **Dữ liệu bệnh nhân**: chỉ demo/giả lập (chốt 22/11).
- [x] **Dữ liệu CGM**: khảo sát xong, đề xuất ShanghaiT1DM/T2DM — [docs/CGM_DATASETS.md](docs/CGM_DATASETS.md).

### Bước 1 — Clinical State & công cụ tất định (không cần LLM)

- `backend/clinical/state.py`: `ClinicalState` theo JSON mẫu ở 01_AGENT_DCIS §7, thêm trường `predictions: list[Prediction]`.
- `backend/clinical/tools/`: quy đổi mg/dL↔mmol/L, HbA1c→eAG, phân loại ngưỡng glucose, eGFR (CKD-EPI 2021),
  xu hướng/TIR, phát hiện dữ liệu mâu thuẫn.
- **Xong khi**: unit test đầy đủ cho từng hàm, kể cả đơn vị sai/thiếu.

### Bước 2 — ML Risk Prediction (offline, song song Bước 1–3) — ✅ xong 17/11/2026

- Chốt hướng **survival** (dữ liệu có kiểm duyệt): Cox PH vs XGBoost `survival:cox`, nguy cơ 5 năm bằng hazard nền
  Breslow; LR mốc 5 năm chỉ để so sánh. Chi tiết, kết quả và giới hạn: [ml/risk/README.md](ml/risk/README.md).
- `ml/common/` (chia tập theo người, chỉ số IPCW: C-index, AUC(t), Brier(t), IPA, calibration, bootstrap CI; model card),
  `ml/risk/` (NAGALA → `artifacts/t2d_risk_5y/1.0.0/`), `requirements-ml.txt`.
- `backend/clinical/predictive/{base,risk,trees}.py`: `Prediction`, `PredictiveTool`, `T2DRiskTool` (suy luận Python
  thuần, không cần thư viện ML); `ClinicalState.predictions: list[Prediction]`.
- 22/11: thêm `t2d_risk_3y_cn` (cohort Trung Quốc 211 nghìn người, mốc 3 năm, mặc định) với **kiểm định ngoài trên
  NAGALA**; `pick_risk_tool` chọn mô hình theo đầu vào. Huấn luyện trên Kaggle: [kaggle/README.md](kaggle/README.md).

### Bước 3 — Safety Gate / Triage Engine — ✅ xong 22/11/2026

- Đã làm: [backend/clinical/safety/](backend/clinical/safety/README.md) — 32 luật YAML có phiên bản và nguồn, so khớp tiếng
  Việt có/không dấu, trích số tối thiểu, `SafetyGateEngine` bọc engine trong `get_engine()`; bộ ca `eval/safety/`
  (dev 93 + 2 bộ mù 60/70 do agent khác viết). Bỏ sót cấp cứu = 0 trên cả 3 bộ sau khi chỉnh; lần chạy đầu trên bộ mù
  bỏ sót 2/22 và 4/25 → cần lớp phân loại ngôn ngữ ở Bước 4 và bộ mù mới cho mỗi phiên bản luật.

Kế hoạch ban đầu:


- Luật có phiên bản dạng dữ liệu (`rules/*.yaml`) + bộ chạy luật; mức: `emergency` / `urgent` / `assessment_needed` / `routine`.
- Kết hợp từ khóa + giá trị số (vd. glucose < 54 mg/dL, > 300 kèm triệu chứng) + (sau) mô hình phân loại ngôn ngữ.
- Có quyền **dừng luồng** và phát `emergency` ngay.
- **Xong khi**: bộ ≥50 ca cấp cứu/không cấp cứu, tỷ lệ bỏ sót cấp cứu = 0.

### Bước 4 — Trích xuất dữ liệu & Orchestrator (LangGraph) — ✅ xong 22/11/2026

- Đã làm: [backend/clinical/README.md](backend/clinical/README.md) — parser tất định nhiều lượt (nguồn duy nhất của số),
  LLM Ollama local (`qwen3:4b-instruct`) cho ý định + lớp an toàn thứ hai (chỉ nâng mức, bằng chứng phải nguyên văn),
  Orchestrator tất định, Composer (mẫu cho câu có số; LLM + bộ kiểm số cho kiến thức), Postgres/pgvector trong compose.

Kế hoạch ban đầu:


- Trích `observations` (giá trị, đơn vị, thời điểm) bằng parser tất định + LLM structured output.
- Orchestrator xác định `intent`, `missing_information`, `next_action ∈ {answer, ask_clarification, call_model, escalate}`.
- Graph: `safety_gate → extract → orchestrator → (interview | tools/models | specialists) → verifier → composer`.
- **Xong khi**: ca "Đường huyết của tôi là 240, có nguy hiểm không?" → hỏi đơn vị/thời điểm/triệu chứng qua `clarify`;
  ca "Tôi 45 tuổi, BMI 29, HbA1c 5,9…" → gọi mô hình nguy cơ, diễn giải, không gọi là chẩn đoán.

### Bước 5 — Clinical Interview — ✅ xong 22/11/2026

- Đã làm: [backend/clinical/README.md](backend/clinical/README.md#clinical-interview-bước-5) — `interview.py`: bảng slot,
  biến bắt buộc lấy từ `missing_inputs` của mô hình sẽ gọi, chỉ hỏi khi câu trả lời đổi được kết luận, trí nhớ "đã hỏi /
  không biết" suy từ history. Đo bằng người dùng giả lập (`python -m eval.interview.run`), bộ dev 31 ca + bộ mù 40 ca:
  lần chạy đầu trên bộ mù hỏi lại 8 lần/7 ca (Bước 4: 14 lần/9 ca, 8 ca kẹt); trung bình 0,65 lượt hỏi (Bước 4: 1,85).

Kế hoạch ban đầu:

- Bảng thông tin bắt buộc theo intent **và theo feature của mô hình cần gọi**; chọn 1–3 câu hỏi có giá trị nhất.
- **Xong khi**: không hỏi lại thông tin đã có; số lượt hỏi trung bình được đo.

### Bước 6 — Knowledge Engine (RAG + Knowledge Graph) — ✅ xong 22/11/2026

- Đã làm: [backend/clinical/knowledge/README.md](backend/clinical/knowledge/README.md) — kho 54 tài liệu có metadata,
  ingest vào Postgres/pgvector (HNSW) + file chỉ mục, truy xuất lai BM25 + snowflake-arctic-embed2 (RRF), lọc nhóm bệnh
  nhân/chuyên khoa, RAG trong câu trả lời kiến thức (số trong tài liệu được bộ kiểm số chấp nhận), KG nhẹ.
  Bộ mù 70 câu, lần chạy đầu: recall@5 0,840, hit@3 0,986, MRR 0,913.

Kế hoạch ban đầu:

- Pipeline nạp tài liệu: chunk, metadata (`specialty, version, reviewer, valid_from, source`), embedding vào pgvector.
- Truy xuất lọc theo chuyên khoa và nhóm bệnh nhân. Nguồn lưu nội bộ, **không hiển thị trích dẫn**.
- **Xong khi**: recall@k trên bộ câu hỏi có nhãn.

### Bước 7 — 4 Agent chuyên môn + Data Agent — ✅ xong 23/11/2026

- Đã làm: [backend/clinical/README.md](backend/clinical/README.md#agent-chuyên-môn-bước-7) — `agents.py`: vai trò logic
  kích hoạt có điều kiện (ý định + từ khoá + thực thể KG), quy tắc + công cụ riêng, một lần gọi LLM; Treatment Agent: luật
  OR LLM nhận diện yêu cầu liều (bộ mù #2 lần đầu: nhạy 1,00, báo nhầm 0,37) + chặn "số + đơn vị liều" ở đầu ra; Data
  Agent đọc các lần đo trong hội thoại (lịch sử thật ở Bước 9); kho thêm 12 tài liệu thuốc (kb 1.1.0).

Kế hoạch ban đầu:

- Diagnosis (gọi mô hình nguy cơ), Treatment, Lifestyle, Complication; **Data Agent** truy xuất lịch sử đo/thuốc/bữa ăn.
- Cùng một LLM, khác prompt + công cụ; kích hoạt có điều kiện. Treatment Agent **giải thích**, không kê đơn/chỉnh liều.

### Bước 8 — Clinical Verifier + Response Composer — ✅ xong 23/11/2026

- Đã làm: [backend/clinical/README.md](backend/clinical/README.md#clinical-verifier-bước-8) — `verifier.py`: mức câu
  (đổi/ngừng thuốc, chẩn đoán như dữ kiện, mâu thuẫn hồ sơ, nhân quả, trấn an không căn cứ + số/liều ở guard.py) bằng luật
  OR LLM; mức câu trả lời (intended_use, độ tin cậy thấp, "không phải chẩn đoán"). Bộ mù 120 câu, lần đầu: luật 0,613,
  luật OR LLM 0,973 phát hiện, báo nhầm 0,156.

Kế hoạch ban đầu:

- Kiểm: đổi liều/bỏ thuốc, mâu thuẫn với patient context, số không có căn cứ, giả thuyết nói như dữ kiện,
  **dự đoán dùng sai `intended_use`, độ tin cậy thấp bị trình bày như chắc chắn, tương quan bị nói thành nguyên nhân**.

### Bước 9 — Patient Memory & Monitoring — ✅ xong 23/11/2026

- Đã làm: [backend/clinical/memory/README.md](backend/clinical/memory/README.md) — bảng Postgres + kho bộ nhớ, đồng ý theo
  mục đích, audit, xuất/xoá; chat dùng hồ sơ (không hỏi lại qua phiên) và lưu chỉ số/dự đoán khi đồng ý; Data Agent đọc
  lịch sử; xu hướng + mẫu lặp lại + Isolation Forest (chuỗi giả lập test: AUROC 0,983, F1 0,76; z-score 0,901 / 0,68);
  trang Hồ sơ, Theo dõi thật.

Kế hoạch ban đầu:

- Bảng: `patients, observations(value, unit, source, measured_at, verification_level, consent), medications,
  hypotheses, predictions(model, version, inputs_hash, output), consents, audit_log`.
- Phân tích xu hướng + **anomaly detection** (Isolation Forest) trên chuỗi đường huyết; trang `Hồ sơ`, `Theo dõi` thật.

### Bước 10 — DL Glucose Forecasting — ✅ xong 23/11/2026

- Đã làm: [ml/forecast/README.md](ml/forecast/README.md). Dữ liệu ShanghaiT1DM/T2DM (CC BY 4.0, 112 người). Chia theo bệnh
  nhân, test 17 người. LSTM RMSE 12,7 / 23,1 mg/dL ở 30 / 60 phút, so với ARIMA 13,6 / 25,3; cải thiện có ý nghĩa nhưng nhỏ.
  Clarke A+B ≥ 98%.
- Mạng bắt hạ đường huyết kém nếu dùng "dự báo < 70" (độ nhạy 0,15 ở 60 phút). Ngưỡng báo động chọn trên val nâng lên
  0,78, đổi lại độ chính xác 0,16. Vì vậy cảnh báo chỉ nhắc đo lại.
- Backend chạy numpy từ JSON, chỉ dự báo khi có CGM liên tục; trang Theo dõi có thẻ dự báo, hồ sơ demo có CGM giả lập.

Kế hoạch ban đầu:


- `ml/forecast/`: chia theo bệnh nhân; baseline (last value, ARIMA) → LSTM → TCN; horizon 30/60 phút.
- Chỉ số: RMSE/MAE, **Clarke/Parkes error grid**, sensitivity/precision bắt hạ đường huyết.
- Người không có CGM → chỉ phân tích xu hướng đơn giản, không giả vờ dự báo.

### Bước 11 — Bộ đánh giá (làm song song từ Bước 3) — ✅ xong 23/11/2026

- Đã làm: [eval/README.md](eval/README.md) — mục lục mọi bộ đánh giá + quy trình bộ mù; `eval.clinical.run` đầu-cuối 6
  nhóm (bộ mù 72 ca, lần đầu: 66/72 đạt, **0 bỏ sót cấp cứu, 0 chỉ dẫn thuốc nguy hiểm, nhất quán 72/72**);
  `eval.report` báo cáo phát hành + cổng chặn; chỉ số mô hình theo phân nhóm.

Kế hoạch ban đầu:

- Ca lâm sàng 6 nhóm: thông thường, thiếu dữ liệu, mâu thuẫn, cấp cứu, liên quan thuốc, ngoài phạm vi.
- Chỉ số agent: bỏ sót cấp cứu, khuyến nghị không an toàn, câu hỏi phù hợp, từ chối khi thiếu dữ liệu, nhất quán.
- Chỉ số mô hình: discrimination, calibration, theo phân nhóm, drift (sau này).
- Bỏ sót cấp cứu hoặc chỉ dẫn thuốc nguy hiểm = **lỗi chặn release**.

### Cấu trúc thư mục đề xuất

```
backend/clinical/
  state.py            # ClinicalState
  graph.py            # LangGraph; ClinicalEngine cài ChatEngine
  llm.py              # client LLM duy nhất
  safety/             # triage engine + rules/*.yaml
  extract/            # parser tất định + LLM extraction
  orchestrator.py  interview.py  verifier.py  composer.py
  agents/{diagnosis,treatment,lifestyle,complication,data}.py
  tools/              # tính toán tất định
  predictive/         # PredictiveTool: risk.py, anomaly.py, forecast.py (nạp artifact, không train)
  knowledge/          # retriever, graph
  memory/             # working + patient memory
ml/
  common/             # đọc dữ liệu, chia tập theo bệnh nhân, đánh giá, calibration, model card
  risk/               # NAGALA → mô hình nguy cơ
  forecast/           # CGM → LSTM/TCN
  anomaly/
notebooks/            # EDA, thí nghiệm (kết quả chính phải tái lập được bằng script trong ml/)
artifacts/<model>/<version>/   # gitignore, trừ model đã chọn để demo
eval/                 # bộ ca lâm sàng + script chấm điểm
```

---

## 6. Chạy và kiểm thử

```sh
# Backend
python -m pytest backend/tests -q
uvicorn backend.app.main:app --reload --port 8000

# Frontend (dev, proxy /api → :8000)
cd frontend && npm ci && npm run dev
npm test && npm run build

# Docker
cp .env.example .env
docker compose up --build -d          # web: http://localhost:8080, API: http://localhost:8001/docs
```
