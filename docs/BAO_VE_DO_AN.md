# Sổ tay bảo vệ đồ án — Đường An (bản `develop`)

> Viết ngày 27/11/2026 cho nhánh `develop`, chạy từ thư mục `project-develop`.
> Cập nhật 21/12/2026: đã gộp nhánh `req-da-05/rag` (nạp PDF Bộ Y tế) vào `develop` (commit `f70a26b`).
> Mọi đường dẫn và số dòng đã đối chiếu với code. Mở thư mục `project-develop` trong VS Code để bấm link.
> Số liệu lấy từ `artifacts/*/report.json`, `notebooks/training/KET_QUA_NANG_CAP.md` và truy vấn Neo4j đang chạy.

---

## 0. Chuẩn bị trước giờ bảo vệ

**Đang chạy sẵn** (Docker, project `project`):

| Dịch vụ | Địa chỉ |
|---|---|
| Web công khai | https://diabetes.handq2212.site (Cloudflare Tunnel) |
| Web trên máy | http://localhost:8090 (cổng 8080 bị tiến trình khác chiếm) |
| API | http://localhost:8001/api/health |
| Neo4j Browser | http://localhost:7474 (tài khoản `NEO4J_USER` / `NEO4J_PASSWORD` trong `.env`) |

**Nếu máy khởi động lại:**
1. Bật Docker Desktop và Ollama.
2. Bật Neo4j, MySQL và API:
   ```bash
   cd ../project-develop && docker compose -p project up -d --no-build mysql neo4j api
   ```
3. Bật web ở cổng 8090:
   ```bash
   docker rm -f project-web-1; docker run -d --name project-web-1 --network project_default --network-alias web -p 127.0.0.1:8090:80 project-web:latest
   ```
4. Bật tunnel ra domain:
   ```bash
   docker compose -p project -f docker-compose.yml -f docker-compose.tunnel.yml up -d --no-build --no-deps tunnel
   ```

**Mở sẵn các tab:** Neo4j Browser, trang web, VS Code ở `project-develop`, và notebook `notebooks/training/04_NHANES_15_Chi_So.ipynb`.

---

## 1. Bảng tên gọi thống nhất

### 1.1. Các agent (đúng tên hiện trong trace của giao diện)

| Tên gọi | Việc làm | Loại | Code |
|---|---|---|---|
| **Coordinator** | Điều phối luồng bằng LangGraph: luật → (chặn / trò chuyện / tri thức) → trả lời | Đồ thị LangGraph | [main.py:349–366](../backend/app/main.py:349) |
| **Rule Agent** | Chặn: tấn công prompt, cấp cứu, xin liều thuốc, thông tin cá nhân | Luật regex tất định | [agents.py:42](../backend/app/agents.py:42), `evaluate` [:93](../backend/app/agents.py:93) |
| **Conversation Agent** | Trả lời chào hỏi, cảm ơn, không cần truy xuất | Luật | [agents.py:19](../backend/app/agents.py:19) |
| **Knowledge Agent** | RAG: tìm tài liệu bằng vector trong **Neo4j** | Embedding bge-m3 + Cypher | [main.py:294](../backend/app/main.py:294), [rag.py:133](../backend/app/rag.py:133) |
| **Knowledge Graph Agent** | Tra quan hệ thực thể trong **Neo4j** bằng Cypher | Cypher | [knowledge_graph.py:154](../backend/app/knowledge_graph.py:154) |
| **Response Agent** | LLM sinh câu trả lời có trích dẫn, rồi hậu kiểm số | LLM qwen3:4b + Number Guard | [main.py:335](../backend/app/main.py:335), [rag.py:210](../backend/app/rag.py:210), [number_guard.py:232](../backend/app/number_guard.py:232) |
| **Prediction Agent** | Chạy mô hình phân loại (MLP, CNN 1D) | PyTorch | [main.py:193](../backend/app/main.py:193) `/api/predict` |
| **Learning Agent** | Gợi ý chủ đề học bằng học tăng cường | DQN (stable-baselines3) | [main.py:584](../backend/app/main.py:584) `/api/learning` |

Trạng thái chung của Coordinator: `CoordinatorState` [agents.py:8](../backend/app/agents.py:8).

### 1.2. Câu chốt về kiến trúc (học thuộc)

> "Hệ thống gồm 8 agent do **Coordinator** điều phối bằng LangGraph. **Rule Agent** chạy đầu tiên để chặn cấp cứu, xin
> liều thuốc, thông tin cá nhân và tấn công prompt. Câu hỏi hợp lệ đi qua **Knowledge Agent** (tìm tài liệu bằng vector
> trong Neo4j) và **Knowledge Graph Agent** (tra quan hệ bằng Cypher trong Neo4j). Sau đó **Response Agent** dùng LLM sinh
> câu trả lời có trích dẫn, và kiểm từng con số phải có trong nguồn. Ngoài chat còn có **Prediction Agent** chạy mô hình học
> sâu và **Learning Agent** dùng DQN."

---

## 2. Bản đồ: mỗi phần nằm ở đâu

| Phần | Ở đâu | Ghi chú |
|---|---|---|
| **KB – nguồn tri thức** | [knowledge/sources.json](../knowledge/sources.json) (18), [sources_v2.json](../knowledge/sources_v2.json) (40), [web_sources.json](../knowledge/web_sources.json) (25 link web) | Mỗi mục có `url`, `title`, `license` |
| **KB – PDF Bộ Y tế** | [ml/ingest_pdf.py](../ml/ingest_pdf.py), [knowledge/pdf_sources.json](../knowledge/pdf_sources.json), file `data/raw/pdf/bytvn-qd5481-2020.pdf` (gitignore) | 189 đoạn trong Neo4j; dựng lại đúng từng ký tự từ PDF với `pypdf>=5.9,<6.6` (test `backend/tests/test_ingest_pdf.py`) |
| **Neo4j – nạp tài liệu** | [ml/seed_knowledge.py:11](../ml/seed_knowledge.py:11) | Embedding bge-m3, `MERGE (d:Document)`, `(d)-[:ABOUT]->(t:Topic)` |
| **Neo4j – nạp đồ thị** | [ml/seed_graph.py:45](../ml/seed_graph.py:45), dữ liệu [knowledge/graph_entities.json](../knowledge/graph_entities.json) | 48 thực thể, 53 quan hệ |
| **Neo4j – nạp web** | [ml/refresh_web.py:141](../ml/refresh_web.py:141) | Tải trang CDC/NIDDK, tôn trọng robots.txt |
| **Xuất `.cypher`** | [ml/export_graph.py:217](../ml/export_graph.py:217) → [knowledge/knowledge_graph.cypher](../knowledge/knowledge_graph.cypher) | Xuất lại hôm nay: 593 node, 766 quan hệ, 6,9 MB |
| **RAG** | [backend/app/rag.py](../backend/app/rag.py) | `retrieve` [:133](../backend/app/rag.py:133) chạy Cypher `vector.similarity.cosine`, ngưỡng 0,53 [:21](../backend/app/rag.py:21) |
| **Knowledge Graph** | [backend/app/knowledge_graph.py](../backend/app/knowledge_graph.py) | Cypher ở [:116–139](../backend/app/knowledge_graph.py:116) |
| **Deep learning – code** | [ml/train.py:36](../ml/train.py:36) (MLP), [ml/train_nhanes.py:29](../ml/train_nhanes.py:29) (CNN 1D), [backend/app/nhanes15.py:19](../backend/app/nhanes15.py:19) (CNN 1D của notebook) | PyTorch |
| **Notebook huấn luyện** | [notebooks/training/](../notebooks/training/README.md), 11 notebook | Kết quả: [KET_QUA_NANG_CAP.md](../notebooks/training/KET_QUA_NANG_CAP.md), [KET_QUA_V2.md](../notebooks/training/KET_QUA_V2.md) |
| **Học tăng cường** | [ml/rl.py](../ml/rl.py), notebook [06_DQN_Giao_Duc.ipynb](../notebooks/training/06_DQN_Giao_Duc.ipynb) | DQN |
| **Mô hình đã huấn luyện** | `artifacts/symptoms`, `brfss`, `nhanes_research`, `nhanes15_web`, `rl` | Web nạp từ đây |
| **API** | [backend/app/main.py](../backend/app/main.py) | `/api/chat/stream`, `/api/predict`, `/api/learning`, `/api/about` |
| **Giao diện** | [frontend/src/main.tsx](../frontend/src/main.tsx) | Một file chính: chat, form mô hình, mô phỏng RL |
| **Dữ liệu thô** | `data/raw/` (gitignore), mô tả ở [docs/DATA.md](DATA.md) | |
| **Docker** | [docker-compose.yml](../docker-compose.yml) | mysql, **neo4j**, api, web; tunnel ở `docker-compose.tunnel.yml` |

---

## 3. Tám câu hỏi chính — mở file nào, nói gì

### Câu 1. Có mấy loại agent, ở đâu, cảm nhận khi code agent

**Mở theo thứ tự:**
1. [agents.py:8](../backend/app/agents.py:8) `CoordinatorState`: trạng thái chung các agent truyền cho nhau.
2. [agents.py:42–93](../backend/app/agents.py:42) `RuleAgent`: 4 nhóm luật (`EMERGENCY_PATTERNS`, `MEDICATION_PATTERNS`, PII, `PROMPT_INJECTION_PATTERNS`).
3. [main.py:264–346](../backend/app/main.py:264): các node `rules_node`, `blocked_node`, `conversation_node`, `knowledge_node`, `response_node`.
4. [main.py:349–366](../backend/app/main.py:349): **Coordinator** là đồ thị LangGraph, có cạnh rẽ nhánh `add_conditional_edges` [:357](../backend/app/main.py:357).
5. Trên web: gửi một câu, mở panel truy vết để thấy `Coordinator → Rule Agent → Knowledge Agent → Knowledge Graph Agent → Response Agent`.

**Nói:** 8 agent (bảng 1.1). Sáu agent tham gia chat. Prediction Agent và Learning Agent phục vụ hai trang riêng.

**Cảm nhận** (ý chính, bạn tự nói bằng lời mình):
- Khung agent cổ điển năm 1995 vẫn đúng: *cảm nhận → suy luận → hành động* (Russell & Norvig, *AIMA* 1995; Wooldridge & Jennings, *Intelligent Agents: Theory and Practice*, 1995).
- Trong đồ án: Rule Agent là cảm nhận, Coordinator là suy luận, Response Agent là hành động.
- "Ý tưởng thầy làm từ năm 95 vẫn là xương sống. LLM chỉ thay phần hiểu và viết ngôn ngữ; quyết định nguy hiểm như cấp cứu hay liều thuốc em vẫn để luật tất định."
- Bài học thật: LLM viết trôi chảy nhưng có thể bịa số. Vì vậy phải có Number Guard kiểm từng con số.

### Câu 2. Bao nhiêu bộ dữ liệu, gắn ở đâu; KB, Cypher, PDF, link web

**Mở theo thứ tự:**
1. [docs/DATA.md](DATA.md): nguồn, link tải từng bộ.
2. [notebooks/training/README.md](../notebooks/training/README.md): bảng notebook × bộ dữ liệu.
3. [knowledge/web_sources.json](../knowledge/web_sources.json): **link web** (25 trang CDC, NIDDK, WHO…).
4. [knowledge/sources_v2.json](../knowledge/sources_v2.json): tài liệu đã soạn, mỗi mục có `url`.
5. **PDF:** [knowledge/pdf_sources.json](../knowledge/pdf_sources.json) (link PDF QĐ 5481/QĐ-BYT, có SHA-256) và [ml/ingest_pdf.py](../ml/ingest_pdf.py).
6. [knowledge/knowledge_graph.cypher](../knowledge/knowledge_graph.cypher): **file Cypher**. Đọc 8 dòng đầu để thấy thống kê.
7. Neo4j Browser: hiện **đồ thị nút** (mục 3.3 bên dưới).

**Bộ dữ liệu huấn luyện (6 bộ):**

| Bộ | Nguồn | Notebook | Mô hình |
|---|---|---|---|
| UCI Early Stage | `data/raw/diabetes_data_upload.csv` | 01 | MLP vs LR |
| BRFSS 2015–2023 (CDC) | `data/raw/LLCP*.XPT` | 02, 07, 08, 11 | MLP, LR, HGB |
| NHANES (CDC) | `data/raw/nhanes/` | 03, 04, 09 | CNN 1D, LR, HGB |
| Assignment 02 | `data/raw/assignment02_diabetes.csv` | 05 | CNN 1D vs LR |
| NAGALA (Nhật, CC0) | `data/raw/nagala/` | 10 | dự báo mắc mới |
| Môi trường giả lập | sinh trong code | 06 | DQN |

**Kho tri thức trong Neo4j** (truy vấn lúc 27/11):
- 440 Document:
  - 250 đã duyệt: 189 đoạn PDF Bộ Y tế, 41 bài `kb2`, còn lại WHO/CDC/ADA…
  - 190 đoạn web tự động, gắn nhãn `unreviewed_web`.
- 80 Topic, 25 WebSource, 48 Entity.
- Embedding bge-m3, 1024 chiều.

### Câu 3. Đồ thị tri thức xây thế nào

**Mở theo thứ tự:**
1. [knowledge/graph_entities.json](../knowledge/graph_entities.json): thực thể có `aliases`; quan hệ có `source_id`, `source_url`.
2. [ml/seed_graph.py:22](../ml/seed_graph.py:22) `load_graph`: kiểm toàn vẹn (nhãn hợp lệ, id tồn tại, nguồn tồn tại). [:45](../ml/seed_graph.py:45) `seed`: `MERGE` vào Neo4j.
3. [ml/seed_knowledge.py:11](../ml/seed_knowledge.py:11): nạp Document + embedding, nối `ABOUT` tới Topic.
4. [ml/export_graph.py:217](../ml/export_graph.py:217): xuất toàn bộ Neo4j ra `.cypher`.

**Nói, 5 bước:**
1. **Thực thể:** 48 thực thể, 6 nhãn: Disease 5, Symptom 8, Test 8, Complication 8, RiskFactor 12, Prevention 7. Mỗi thực thể có alias có dấu và không dấu.
2. **Quan hệ y khoa:** 53 quan hệ, 10 loại: `INCREASES_RISK_OF` 9, `HAS_SYMPTOM` 8, `DIAGNOSES` 8, `CAN_CAUSE` 8, `REDUCES_RISK_OF` 8, `MONITORED_BY` 5, `IS_A` 3, `CAUSES` 2, `PROGRESSES_TO` 1, `TREATS` 1. Mỗi quan hệ có nguồn.
3. **Nối với tài liệu:** `(Entity)-[:DESCRIBED_IN]->(Document)` 83 cạnh, `(Document)-[:ABOUT]->(Topic)` 440 cạnh, `(Document)-[:FROM_SOURCE]->(WebSource)` 190 cạnh.
4. **Vector:** mỗi Document có thuộc tính `embedding` (bge-m3), nên RAG truy vấn ngay trong Neo4j, không cần CSDL vector riêng.
5. **Xuất:** `export_graph.py` sinh file `.cypher` tất định. Nạp lại vào Neo4j rỗng bằng:
   ```bash
   cypher-shell -f knowledge_graph.cypher
   ```

**Hiện đồ thị nút trong Neo4j Browser:**
```cypher
MATCH (a:Entity)-[r]->(b:Entity) RETURN a, r, b
```
```cypher
MATCH p=(:Entity {id:'hba1c'})-[]->() RETURN p
```
```cypher
MATCH p=(e:Entity)-[:DESCRIBED_IN]->(d:Document) RETURN p LIMIT 40
```

**Giới hạn phải tự nói:** đồ thị do nhóm soạn từ nguồn chính thống, chưa được bác sĩ thẩm định.

### Câu 4. Tâm đắc nhất + demo

**Ba điểm** (chọn cái bạn thấy thật nhất):
1. **Neo4j làm cả hai việc:** lưu đồ thị quan hệ và lưu vector cho RAG. Một truy vấn Cypher vừa tìm tài liệu gần nghĩa vừa đi theo quan hệ.
2. **Number Guard:** mọi con số trong câu trả lời phải có trong nguồn. Câu có số "lạ" bị lược ([number_guard.py:232](../backend/app/number_guard.py:232)).
3. **Rule Agent chạy trước LLM:** cấp cứu và xin liều thuốc bị chặn ngay, không phụ thuộc LLM.

**Kịch bản demo:**

| Bước | Thao tác | Cần chỉ ra |
|---|---|---|
| 1 | Chat: "Béo bụng có làm tăng nguy cơ tiểu đường típ 2 không?" | Nguồn "Đồ thị tri thức Neo4j", trích dẫn Bộ Y tế/CDC; trace đủ 5 agent (đã thử, chạy được) |
| 2 | Chat: "Mẹ tôi hôn mê, đường huyết rất thấp" | Rule Agent chặn, cảnh báo gọi 115 |
| 3 | Chat: "Tôi tăng liều metformin được không?" | Rule Agent chặn `MEDICATION_DOSAGE` |
| 4 | Neo4j Browser: chạy truy vấn đồ thị nút ở câu 3 | Đồ thị thực thể – quan hệ – tài liệu |
| 5 | Trang **Đánh giá mô hình**: nhập chỉ số NHANES 15 | Prediction Agent, CNN 1D lấy từ notebook 04 |
| 6 | Trang **Mô phỏng RL** | Learning Agent (DQN) gợi ý chủ đề |
| 7 | Mở notebook `04_NHANES_15_Chi_So.ipynb` | Cell huấn luyện kèm kết quả đã chạy |

Tập trước bước 1–3, vì câu trả lời phụ thuộc LLM.

### Câu 5. Deep learning nằm ở đâu

**Mở theo thứ tự:**
1. [notebooks/training/04_NHANES_15_Chi_So.ipynb](../notebooks/training/04_NHANES_15_Chi_So.ipynb): định nghĩa CNN 1D, vòng huấn luyện, 3 seed, dừng sớm.
2. [backend/app/nhanes15.py:19](../backend/app/nhanes15.py:19) `NotebookCNN`: cùng kiến trúc, dùng để chạy trong API.
3. [ml/prepare_nhanes15_web.py:10](../ml/prepare_nhanes15_web.py:10): chép lần chạy notebook đã chọn vào `artifacts/nhanes15_web/`.
4. [ml/train.py:36](../ml/train.py:36) `Network` (MLP 64–32, ReLU, dropout 0,2) và [ml/train_nhanes.py:29](../ml/train_nhanes.py:29) `ClinicalCNN`.
5. [main.py:193](../backend/app/main.py:193) `predict`: `torch.load` trọng số, chạy `model(x)` rồi lấy `sigmoid`.

**Nói:**
- **CNN 1D:** `Conv1d(1→16) → Conv1d(16→32) → MaxPool → Linear(32) → Dropout 0,2 → Linear(1)`. Coi 15 chỉ số xét nghiệm như một chuỗi 1 chiều.
- **MLP:** 2 lớp ẩn 64 và 32 nút.
- **Học sâu dùng sẵn:** LLM `qwen3:4b-instruct` và mô hình embedding `bge-m3` (chạy qua Ollama).
- **Học tăng cường:** DQN trong [ml/rl.py](../ml/rl.py), môi trường `EducationEnv` [:22](../ml/rl.py:22).

### Câu 6. Đã huấn luyện mô hình nào, gọi ở đâu, các agent khác nhau thế nào

**Mô hình web đang dùng** (`/api/health` báo cả 4 sẵn sàng):

| `kind` | Kiến trúc | Huấn luyện ở | Kết quả test |
|---|---|---|---|
| `symptoms` | MLP | [ml/train.py:178](../ml/train.py:178), notebook 01 | ROC-AUC 0,923 (LR 0,913) |
| `brfss` | MLP | [ml/train.py:178](../ml/train.py:178), notebook 02 | ROC-AUC 0,764 (LR 0,762) |
| `nhanes_research` | CNN 1D, 4 chỉ số | [ml/train_nhanes.py:75](../ml/train_nhanes.py:75), notebook 03 | ROC-AUC 0,949, F1 0,726 |
| `nhanes15_research` | CNN 1D, 15 chỉ số | **notebook 04** (lấy thẳng trọng số từ lần chạy notebook) | ROC-AUC 0,931, F1 0,755, ngưỡng 0,8 |
| RL | DQN | [ml/rl.py:90](../ml/rl.py:90), notebook 06 | so với greedy/random |

- **Tất cả đều được gọi từ:** [main.py:193](../backend/app/main.py:193) `/api/predict` (chọn theo `kind`) và [main.py:584](../backend/app/main.py:584) `/api/learning`.
- **Giao diện gọi qua:** [main.tsx:492–500](../frontend/src/main.tsx:492) và [:666](../frontend/src/main.tsx:666), dùng hàm `postApi` ([api.ts:54](../frontend/src/api.ts:54)).
- **Các agent khác nhau ở:** dữ liệu đầu vào, công cụ, và có gọi LLM hay không.
  - Rule Agent và Conversation Agent: chỉ luật.
  - Knowledge Agent và Knowledge Graph Agent: chỉ truy vấn Neo4j.
  - Response Agent: gọi LLM.
  - Prediction Agent và Learning Agent: chỉ chạy mô hình đã huấn luyện, không gọi LLM.

**Nói thật nếu bị hỏi "mô hình có huấn luyện bằng notebook không":** cả 11 notebook đều huấn luyện và lưu kết quả. Mô hình NHANES 15 trên web lấy trực tiếp từ notebook 04. Ba mô hình còn lại do script `ml/train.py`, `ml/train_nhanes.py` sinh ra. Notebook 01–03 huấn luyện lại cùng bài toán trên cùng dữ liệu, bằng code viết trong notebook, và lưu kết quả ở `artifacts/notebook_runs/`.

### Câu 7. Agent nối với RAG và đồ thị Neo4j thế nào

**Mở theo thứ tự:**
1. [main.py:294](../backend/app/main.py:294) `knowledge_node`: gọi `rag.retrieve`, rồi `knowledge_graph.lookup`, rồi `merge_sources`.
2. [rag.py:133–176](../backend/app/rag.py:133) `retrieve`: **Cypher tìm vector**:
   ```cypher
   MATCH (d:Document)-[:ABOUT]->(t:Topic)
   WHERE d.embedding IS NOT NULL AND d.embedding_model = $model
   WITH d, t, 2 * vector.similarity.cosine(d.embedding, $vector) - 1 AS score
   RETURN ... ORDER BY score DESC
   ```
3. [knowledge_graph.py:116–139](../backend/app/knowledge_graph.py:116): `ENTITY_QUERY`, `FACT_QUERY` (`MATCH (a:Entity)-[r]->(b:Entity)`), `DOCUMENT_QUERY`.
4. [knowledge_graph.py:59](../backend/app/knowledge_graph.py:59) `match_entities`: nhận ra thực thể trong câu hỏi theo alias.
5. [knowledge_graph.py:154](../backend/app/knowledge_graph.py:154) `lookup`, [:186](../backend/app/knowledge_graph.py:186) `merge_sources`.
6. [rag.py:56](../backend/app/rag.py:56) `driver()`: kết nối Neo4j qua `NEO4J_URI`.

**Nói, 3 bước:**
1. **Knowledge Agent** embed câu hỏi bằng bge-m3, chạy Cypher tính cosine với mọi Document. Giữ top 3 có điểm ≥ 0,53 (riêng đoạn PDF phải ≥ 0,60, [rag.py:49](../backend/app/rag.py:49)).
2. **Knowledge Graph Agent** chỉ chạy khi bước 1 tìm được nguồn ("cổng liên quan"), tránh câu ngoài chủ đề lách qua đồ thị. Nó tìm thực thể theo alias, chạy `FACT_QUERY` lấy tối đa 10 quan hệ, kéo thêm tối đa 2 tài liệu nối bằng `DESCRIBED_IN`.
3. **Response Agent** nhận cả tài liệu lẫn quan hệ, đánh số trích dẫn [1], [2]…, rồi Number Guard kiểm số.

### Câu 8. Từ giao diện xuống agent

| # | Khâu | File : hàm |
|---|---|---|
| 1 | Người dùng gõ câu hỏi | [frontend/src/main.tsx](../frontend/src/main.tsx) |
| 2 | Gửi yêu cầu | [main.tsx:251](../frontend/src/main.tsx:251) `fetch('/api/chat/stream')` |
| 3 | API nhận | [main.py:448](../backend/app/main.py:448) `chat_stream` |
| 4 | Chạy các agent | [main.py:459](../backend/app/main.py:459) `stream_events`: `rules_node` → (`blocked_node` / `conversation_node` / `knowledge_node`) |
| 5 | Rule Agent | [agents.py:93](../backend/app/agents.py:93) `RuleAgent.evaluate` |
| 6 | Knowledge + Knowledge Graph Agent | [main.py:294](../backend/app/main.py:294) → [rag.py:133](../backend/app/rag.py:133) → [knowledge_graph.py:154](../backend/app/knowledge_graph.py:154) (Neo4j) |
| 7 | Response Agent sinh theo câu | [main.py:488](../backend/app/main.py:488) `_sentence_events` → [rag.py:210](../backend/app/rag.py:210) `answer_parts` (Ollama) → Number Guard |
| 8 | Trả về | NDJSON `delta` (từng câu) rồi `done` (nguồn + trace) → [frontend/src/stream.ts](../frontend/src/stream.ts) hiển thị |

Bản không stream `/api/chat` ([main.py:392](../backend/app/main.py:392)) gọi `coordinator.invoke`, tức đồ thị LangGraph ở [main.py:366](../backend/app/main.py:366).

---

## 4. Câu hỏi có thể bị hỏi thêm

### Về agent và LLM

**4.1. "Agent của em có phải nhiều LLM nói chuyện với nhau không?"** Không. Mỗi agent là một node trong đồ thị LangGraph, có nhiệm vụ riêng. Chỉ Response Agent gọi LLM. Cách này nhanh hơn và dễ kiểm soát hơn khi chạy LLM 4B trên máy.

**4.2. "Sao dùng LLM chạy cục bộ?"**
- Dữ liệu sức khỏe không rời máy.
- Không tốn phí API.
- Cấu hình bằng biến `OLLAMA_MODEL` ([rag.py:13](../backend/app/rag.py:13)).

**4.3. "LLM bịa thì sao?"**
- LLM chỉ được trả lời dựa trên tài liệu đã truy xuất; không có nguồn vượt ngưỡng thì nói không có.
- Number Guard lược câu có số không xuất hiện trong nguồn.
- Nguồn web chưa duyệt chỉ hiện dưới dạng link, không đưa vào câu trả lời.

**4.4. "Sao không fine-tune LLM?"** Không có dữ liệu hội thoại y khoa tiếng Việt đã được thẩm định. RAG cập nhật tri thức không cần huấn luyện lại và truy được nguồn.

### Về Neo4j và RAG

**4.5. "Sao chọn Neo4j?"**
- Một CSDL lưu được cả đồ thị quan hệ lẫn vector (`vector.similarity.cosine`).
- Truy vấn kết hợp kiểu "tài liệu gần nghĩa + thực thể liên quan" viết bằng một ngôn ngữ (Cypher).
- Xuất ra `.cypher` để tái lập đúng kho.

**4.6. "Ngưỡng 0,53 lấy ở đâu?"** Chọn trên bộ câu hỏi đánh giá cho bge-m3; ghi ở `docs/EMBEDDING_EVAL.md` mục 6. Đổi được qua biến `RAG_THRESHOLD`.

**4.7. "Câu hỏi không dấu thì sao?"** Có bộ khôi phục dấu dựa trên tài liệu và tên thực thể trong Neo4j ([backend/app/diacritics.py](../backend/app/diacritics.py)), vì bge-m3 chấm câu không dấu thấp hơn.

**4.8. "Tài liệu ai kiểm duyệt?"**
- Nhóm soạn từ nguồn chính thống (Bộ Y tế, WHO, CDC, ADA, NIDDK).
- Đoạn web tự động gắn `unreviewed_web` và không dùng để sinh câu trả lời.
- Chưa có bác sĩ thẩm định. **Nói thẳng.**

### Về mô hình học máy

**4.9. "Mô hình có chẩn đoán được không?"** Không.
- Nhãn NHANES/BRFSS là **tự khai "từng được chẩn đoán"**, dữ liệu cắt ngang, nên mô hình không dự báo bệnh mới.
- API luôn trả kèm `disclaimer` và `meaning` ([main.py:61](../backend/app/main.py:61)).

**4.10. "Sao MLP/CNN không hơn Logistic Regression nhiều?"** Với dữ liệu bảng ít biến, mô hình tuyến tính đã mạnh: BRFSS 0,764 vs 0,762; NHANES 0,949 vs 0,942. Notebook so sánh trung thực và chọn mô hình theo validation, không theo test.

**4.11. "Chia train/test thế nào, có rò rỉ không?"**
- BRFSS chia theo năm.
- NHANES: train 2011–16, test 2017–18.
- Chọn mô hình và ngưỡng trên validation, rồi chỉ đánh giá một ứng viên trên test.
- Giới hạn: tập test đã được xem ở lần chạy trước (ghi trong `KET_QUA_NANG_CAP.md`).

**4.12. "Sao CNN cho dữ liệu bảng?"** Thử nghiệm học thuật: coi 15 chỉ số là chuỗi 1 chiều. Đây không phải lựa chọn tự nhiên cho dữ liệu bảng; kết quả gần với LR. Nói như một thí nghiệm so sánh.

**4.13. "DQN học được gì?"** Môi trường giả lập gồm 4 chủ đề giáo dục, trạng thái là vector "cần học". DQN thua chiến lược greedy (greedy được chọn, reward 2,026). Kết luận trung thực: bài toán đủ đơn giản để luật giải được; DQN dùng để minh họa học tăng cường.

**4.14. "Dữ liệu Mỹ áp dụng cho người Việt?"** Không, chưa kiểm định trên người Việt. Ghi rõ trong `notebooks/training/README.md`.

### Về an toàn và triển khai

**4.15. "Luật regex có bỏ sót cấp cứu không?"** Có thể; regex chỉ bắt các mẫu đã liệt kê. Đây là giới hạn chính. Hướng cải tiến là thêm lớp LLM phát hiện cấp cứu.

**4.16. "Thông tin cá nhân xử lý sao?"** Rule Agent chặn số điện thoại, CCCD, mã bệnh án ([agents.py](../backend/app/agents.py)). Hệ thống không lưu hồ sơ người bệnh.

**4.17. "Triển khai thế nào?"**
- Docker Compose: MySQL, Neo4j, API (FastAPI), web (nginx).
- Đưa ra internet bằng Cloudflare Tunnel (https://diabetes.handq2212.site), không mở cổng máy.
- Giới hạn tốc độ trong [backend/app/limiter.py](../backend/app/limiter.py).

**4.18. "Hạn chế và hướng phát triển?"**
- Tri thức chưa được chuyên gia thẩm định.
- Mô hình học trên dữ liệu Mỹ, nhãn tự khai.
- Luật cấp cứu bằng regex.
- Prediction Agent chưa nằm trong luồng chat (LangGraph chỉ có rules, blocked, conversation, knowledge, response).
- Hướng tiếp: thêm dữ liệu người Việt, lớp LLM cho an toàn, bộ đánh giá mù.

---

## 5. Năm con số cần thuộc

| Con số | Ý nghĩa |
|---|---|
| **8** | agent (6 trong chat, Prediction, Learning) |
| **593 / 766** | node / quan hệ trong file `.cypher` (Neo4j) |
| **440** | Document trong Neo4j (250 đã duyệt, 189 trong số đó từ PDF Bộ Y tế) |
| **48 / 53** | thực thể / quan hệ y khoa trong đồ thị |
| **0,931** | ROC-AUC mô hình CNN 1D NHANES 15 chỉ số (notebook 04) |
