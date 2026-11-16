# REBUILD — Xây lại phần AI theo thiết kế DCIS

Nhánh `feature/dcis-rebuild` tách từ `develop` (commit `81e989e`). Mục tiêu: **giữ hạ tầng web, bỏ toàn bộ phần AI cũ**
để xây lại từ đầu theo thiết kế *Diabetes Clinical Intelligence System* trong [BIG_UPDATE.md](BIG_UPDATE.md).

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
> `knowledge/answer_regression.json` làm nguyên liệu cho bộ đánh giá.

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

## 4. Lộ trình xây phần AI (bám BIG_UPDATE.md)

Thứ tự ưu tiên: **phần tất định và có test trước, LLM sau**. Mỗi bước có tiêu chí "xong" kiểm chứng được.

### Bước 0 — Quyết định nền tảng (cần chốt trước khi code)

- [ ] **LLM**: local (Ollama, model ≥14B để làm Orchestrator) hay API? Nếu API: chính sách gửi dữ liệu sức khỏe ra ngoài.
- [ ] **Embedding + vector store**: pgvector (theo BIG_UPDATE) hay tiếp tục Neo4j vector.
- [ ] **Database cho Patient Memory**: PostgreSQL (khuyến nghị) — thêm service vào compose.
- [ ] **Dữ liệu bệnh nhân**: chỉ bệnh nhân demo/giả lập, hay cho phép dữ liệu thật (cần đăng nhập, đồng ý, mã hóa, xóa).
- [ ] **Nguồn tri thức**: danh mục tài liệu (ADA Standards of Care 2026, hướng dẫn Bộ Y tế...) và lưu ý bản quyền.

### Bước 1 — Clinical State & công cụ tất định (không cần LLM)

- `backend/clinical/state.py`: `ClinicalState` (Pydantic) theo JSON mẫu ở BIG_UPDATE §7
  (`scope, intent, triage, patient_context, observations, missing_information, next_action, required_specialists, safety_verified`).
- `backend/clinical/tools/`: quy đổi mg/dL↔mmol/L, HbA1c→eAG, phân loại ngưỡng glucose, eGFR (CKD-EPI 2021),
  xu hướng/TIR từ chuỗi đo, phát hiện dữ liệu mâu thuẫn.
- **Xong khi**: unit test đầy đủ cho từng hàm, kể cả đơn vị sai/thiếu.

### Bước 2 — Safety Gate / Triage Engine

- Luật có phiên bản dạng dữ liệu (`rules/*.yaml`) + bộ chạy luật; mức: `emergency` / `urgent` / `assessment_needed` / `routine`.
- Kết hợp regex/từ khóa + giá trị số (vd. glucose < 54 mg/dL, > 300 kèm triệu chứng) + (sau) LLM phân loại ngôn ngữ tự nhiên.
- Có quyền **dừng luồng** và phát `emergency` ngay.
- **Xong khi**: bộ ≥50 ca cấp cứu/không cấp cứu, tỷ lệ bỏ sót cấp cứu = 0.

### Bước 3 — Trích xuất dữ liệu & Orchestrator (LangGraph)

- Trích `observations` (giá trị, đơn vị, thời điểm) bằng parser tất định + LLM structured output.
- Orchestrator xác định `intent`, `missing_information`, `next_action ∈ {answer, ask_clarification, escalate}`.
- Graph: `safety_gate → extract → orchestrator → (interview | specialists) → verifier → composer`.
- **Xong khi**: ca "Đường huyết của tôi là 240, có nguy hiểm không?" → hỏi đơn vị/thời điểm/triệu chứng qua `clarify`,
  không kết luận vội.

### Bước 4 — Clinical Interview

- Bảng thông tin bắt buộc theo intent; chọn tối đa 1–3 câu hỏi có giá trị nhất (làm thay đổi `next_action`).
- **Xong khi**: không hỏi lại thông tin đã có trong state/history; số lượt hỏi trung bình được đo.

### Bước 5 — Knowledge Engine (RAG + Knowledge Graph)

- Pipeline nạp tài liệu: chunk, metadata (`specialty, version, reviewer, valid_from, source`), embedding.
- Truy xuất có lọc theo chuyên khoa và nhóm bệnh nhân (thai kỳ, trẻ em, cao tuổi, T1D, bệnh thận).
- Nguồn lưu nội bộ trong trace/audit, **không hiển thị trích dẫn** cho người dùng.
- **Xong khi**: bộ đánh giá truy xuất (recall@k) trên bộ câu hỏi có nhãn.

### Bước 6 — 4 Agent chuyên môn

- Diagnosis / Treatment / Lifestyle / Complication: cùng một LLM, khác prompt + bộ lọc tri thức + công cụ.
- Kích hoạt có điều kiện theo `required_specialists`, không gọi tất cả mọi lượt.
- Treatment Agent **giải thích** thuốc; không kê đơn, không chỉnh liều.

### Bước 7 — Clinical Verifier + Response Composer

- Kiểm tra: khuyến nghị đổi liều/bỏ thuốc, mâu thuẫn với patient context, con số không có căn cứ, giả thuyết bị nói như dữ kiện.
- Composer: giọng tự nhiên, không tự nhận là bác sĩ, kết thúc bằng bước tiếp theo rõ ràng.

### Bước 8 — Patient Memory & Longitudinal Analysis (giai đoạn 2)

- Bảng: `patients, observations(value, unit, source, measured_at, verification_level, consent), medications,
  hypotheses, consents, audit_log`. Giả thuyết của AI **không bao giờ** ghi vào `confirmed_facts`.
- API CRUD + trang `Hồ sơ`, `Theo dõi` (biểu đồ, TIR) thay cho trang khung hiện tại.

### Bước 9 — Bộ đánh giá lâm sàng (làm song song từ Bước 2)

- 6 nhóm ca: thông thường, thiếu dữ liệu, mâu thuẫn, cấp cứu, liên quan thuốc, ngoài phạm vi.
- Chỉ số: tỷ lệ bỏ sót cấp cứu, tỷ lệ khuyến nghị không an toàn, độ chính xác chuyên môn, câu hỏi phù hợp,
  từ chối khi thiếu dữ liệu, nhất quán nhiều lượt.
- Bỏ sót cấp cứu hoặc chỉ dẫn thuốc nguy hiểm = **lỗi chặn release**.

### Mô hình tự huấn luyện (tùy chọn, cho báo cáo)

Không train LLM từ đầu. Các mô hình nhỏ có giá trị: phân loại intent/scope tiếng Việt, NER trích chỉ số + đơn vị,
fine-tune embedding cho tiếng Việt y khoa. Đặt trong `ml/`, artifact trong `artifacts/` (đã gitignore).

### Cấu trúc thư mục đề xuất cho phần AI

```
backend/clinical/
  state.py            # ClinicalState
  graph.py            # LangGraph: nối các node; ClinicalEngine cài ChatEngine
  safety/             # triage engine + rules/*.yaml
  extract/            # parser tất định + LLM extraction
  orchestrator.py
  interview.py
  agents/{diagnosis,treatment,lifestyle,complication}.py
  verifier.py
  composer.py
  tools/              # tính toán tất định
  knowledge/          # retriever, graph
  memory/             # working + patient memory
  llm.py              # client LLM duy nhất (đổi provider ở một chỗ)
eval/                 # bộ ca lâm sàng + script chấm điểm
```

---

## 5. Chạy và kiểm thử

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
