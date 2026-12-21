# Sổ tay bảo vệ đồ án — Đường An (bản `develop`)

> Viết ngày 27/11/2026 cho nhánh `develop`, chạy từ thư mục `project-develop`.
> Cập nhật 21/12/2026: đã gộp nhánh `req-da-05/rag` (nạp PDF Bộ Y tế) vào `develop` (commit `f70a26b`).
> Cập nhật 21/12/2026 (tối): **Agent v2** trên nhánh `feature/agent-tools` — Planner Agent chọn tool, máy tính y khoa, Prediction Agent và
> Learning Agent chạy trong chat, bộ nhớ phiên, NHANES 7 chu kỳ, đồ thị 91 thực thể / 132 quan hệ. Chi tiết: báo cáo đồ án mục
> "Nâng cấp Agent v2". **Docker đang chạy vẫn là image cũ của `develop`**: muốn demo Agent v2 phải build lại `api` và `web` từ nhánh này.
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
| **Coordinator** | Điều phối bằng LangGraph: luật → (chặn / trò chuyện / Planner) → router lặp qua kế hoạch → trả lời | Đồ thị LangGraph | [main.py:447](../backend/app/main.py:447) `build_graph`, router [:400](../backend/app/main.py:400) `next_step` |
| **Planner Agent** | Đọc chỉ số trong câu, gộp bộ nhớ phiên, chọn tool | Luật tất định | [planner.py:40](../backend/app/planner.py:40) `make_plan`, node [main.py:304](../backend/app/main.py:304) |
| **Máy tính y khoa** (tool) | BMI, quy đổi glucose mg/dL ↔ mmol/L, HbA1c % ↔ mmol/mol | Code Python | [tools.py:115](../backend/app/tools.py:115), node [main.py:324](../backend/app/main.py:324) |
| **Rule Agent** | Chặn: tấn công prompt, cấp cứu, xin liều thuốc, thông tin cá nhân | Luật regex tất định | [agents.py:53](../backend/app/agents.py:53), `evaluate` [:110](../backend/app/agents.py:110) |
| **Conversation Agent** | Trả lời chào hỏi, cảm ơn, không cần truy xuất | Luật | [agents.py:19](../backend/app/agents.py:19) |
| **Knowledge Agent** | RAG: tìm tài liệu bằng vector trong **Neo4j** | Embedding bge-m3 + Cypher | [main.py:366](../backend/app/main.py:366), [rag.py:133](../backend/app/rag.py:133) |
| **Knowledge Graph Agent** | Tra quan hệ thực thể trong **Neo4j** bằng Cypher | Cypher | node [main.py:374](../backend/app/main.py:374), [knowledge_graph.py:154](../backend/app/knowledge_graph.py:154) |
| **Response Agent** | LLM sinh câu trả lời có trích dẫn (tài liệu + kết quả tool), rồi hậu kiểm số | LLM qwen3:4b + Number Guard | [main.py:433](../backend/app/main.py:433), [rag.py:210](../backend/app/rag.py:210), [number_guard.py:232](../backend/app/number_guard.py:232) |
| **Prediction Agent** | Tool trong chat + trang Đánh giá mô hình: CNN 1D NHANES v2, nạp một lần | PyTorch | [prediction.py:83](../backend/app/prediction.py:83), node [main.py:336](../backend/app/main.py:336), `/api/predict` [:216](../backend/app/main.py:216) |
| **Learning Agent** | Gợi ý chủ đề học tiếp theo trong mỗi lượt chat + trang Mô phỏng RL | DQN (stable-baselines3) + luật | [learning.py:48](../backend/app/learning.py:48), node [main.py:389](../backend/app/main.py:389), `/api/learning` [:701](../backend/app/main.py:701) |

Trạng thái chung của Coordinator: `CoordinatorState` [agents.py:8](../backend/app/agents.py:8).

### 1.2. Câu chốt về kiến trúc (học thuộc)

> "Hệ thống gồm 9 agent do **Coordinator** điều phối bằng LangGraph. **Rule Agent** chạy đầu tiên để chặn cấp cứu, xin
> liều thuốc, thông tin cá nhân và tấn công prompt. Câu hỏi hợp lệ tới **Planner Agent**: nó đọc chỉ số trong câu, nhớ chỉ
> số của các lượt trước, rồi chọn tool — **máy tính y khoa** tính BMI hay đổi đơn vị, **Prediction Agent** chạy mô hình học
> sâu khi người hỏi nêu chỉ số của mình. Sau đó **Knowledge Agent** tìm tài liệu bằng vector trong Neo4j, **Knowledge Graph
> Agent** tra quan hệ bằng Cypher, **Learning Agent** dùng DQN gợi ý chủ đề học tiếp. Cuối cùng **Response Agent** dùng LLM
> viết câu trả lời có trích dẫn cả tài liệu lẫn kết quả tool, và kiểm từng con số phải có trong nguồn."

---

## 2. Bản đồ: mỗi phần nằm ở đâu

| Phần | Ở đâu | Ghi chú |
|---|---|---|
| **KB – nguồn tri thức** | [knowledge/sources.json](../knowledge/sources.json) (18), [sources_v2.json](../knowledge/sources_v2.json) (40), [web_sources.json](../knowledge/web_sources.json) (25 link web) | Mỗi mục có `url`, `title`, `license` |
| **KB – PDF Bộ Y tế** | [ml/ingest_pdf.py](../ml/ingest_pdf.py), [knowledge/pdf_sources.json](../knowledge/pdf_sources.json), file `data/raw/pdf/bytvn-qd5481-2020.pdf` (gitignore) | 189 đoạn trong Neo4j; dựng lại đúng từng ký tự từ PDF với `pypdf>=5.9,<6.6` (test `backend/tests/test_ingest_pdf.py`) |
| **Neo4j – nạp tài liệu** | [ml/seed_knowledge.py:11](../ml/seed_knowledge.py:11) | Embedding bge-m3, `MERGE (d:Document)`, `(d)-[:ABOUT]->(t:Topic)` |
| **Neo4j – nạp đồ thị** | [ml/seed_graph.py:45](../ml/seed_graph.py:45), dữ liệu [knowledge/graph_entities.json](../knowledge/graph_entities.json) | 91 thực thể, 132 quan hệ, 17 loại quan hệ, 7 nhãn |
| **Neo4j – nạp web** | [ml/refresh_web.py:141](../ml/refresh_web.py:141) | Tải trang CDC/NIDDK, tôn trọng robots.txt |
| **Xuất `.cypher`** | [ml/export_graph.py:217](../ml/export_graph.py:217) → [knowledge/knowledge_graph.cypher](../knowledge/knowledge_graph.cypher) | Xuất lại 21/12/2026 sau khi mở rộng đồ thị: 636 node, 950 quan hệ |
| **RAG** | [backend/app/rag.py](../backend/app/rag.py) | `retrieve` [:133](../backend/app/rag.py:133) chạy Cypher `vector.similarity.cosine`, ngưỡng 0,53 [:21](../backend/app/rag.py:21) |
| **Knowledge Graph** | [backend/app/knowledge_graph.py](../backend/app/knowledge_graph.py) | Cypher ở [:116–139](../backend/app/knowledge_graph.py:116) |
| **Deep learning – code** | [ml/train.py:36](../ml/train.py:36) (MLP), [ml/train_nhanes.py:29](../ml/train_nhanes.py:29) (CNN 1D), [backend/app/nhanes15.py:19](../backend/app/nhanes15.py:19) (CNN 1D của notebook) | PyTorch |
| **Notebook huấn luyện** | [notebooks/training/](../notebooks/training/README.md), 11 notebook | Kết quả: [KET_QUA_NANG_CAP.md](../notebooks/training/KET_QUA_NANG_CAP.md), [KET_QUA_V2.md](../notebooks/training/KET_QUA_V2.md) |
| **Học tăng cường** | [ml/rl.py](../ml/rl.py), notebook [06_DQN_Giao_Duc.ipynb](../notebooks/training/06_DQN_Giao_Duc.ipynb) | DQN |
| **Mô hình đã huấn luyện** | `artifacts/symptoms`, `brfss`, `nhanes4_v2`, `nhanes15_v2`, `rl` | Web nạp từ đây; NHANES v2 do [ml/train_nhanes_v2.py](../ml/train_nhanes_v2.py) sinh |
| **Đánh giá chọn tool** | [ml/eval_tool_selection.py](../ml/eval_tool_selection.py), [knowledge/tool_selection_eval.json](../knowledge/tool_selection_eval.json), [tool_selection_holdout.json](../knowledge/tool_selection_holdout.json) | Kết quả ở `artifacts/agent_eval/` |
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
3. [main.py:273–440](../backend/app/main.py:273): các node `rules_node`, `planner_node`, `calculator_node`, `prediction_node`, `knowledge_node`, `graph_node`, `learning_node`, `finish_node`, `response_node`.
4. [main.py:447–472](../backend/app/main.py:447) `build_graph`: **Coordinator** là đồ thị LangGraph; router `next_step` [:400](../backend/app/main.py:400) đọc `plan[step]` để chọn tool kế tiếp. `/api/chat` và `/api/chat/stream` chạy cùng đồ thị.
5. [planner.py:40](../backend/app/planner.py:40) `make_plan`: luật chọn tool.
6. Trên web: gửi "Tôi 55 tuổi, BMI 31, đường huyết lúc đói 135 mg/dL, HbA1c 6,9% thì sao?", mở "Các bước xử lý" để thấy Rule → Planner → Prediction → Knowledge → Knowledge Graph → Learning → Response.

**Nói:** 9 agent và 1 tool (bảng 1.1), tất cả tham gia chat. Prediction Agent và Learning Agent còn phục vụ hai trang riêng.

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
1. **Thực thể:** 91 thực thể, 7 nhãn: Test 21, RiskFactor 19, Symptom 14, Complication 12, Prevention 12, Disease 9, Medication 4. Mỗi thực thể có alias có dấu và không dấu.
2. **Quan hệ y khoa:** 132 quan hệ, 17 loại: 10 loại cũ (`INCREASES_RISK_OF`, `HAS_SYMPTOM`, `DIAGNOSES`, `CAN_CAUSE`, `REDUCES_RISK_OF`, `MONITORED_BY`, `IS_A`, `CAUSES`, `PROGRESSES_TO`, `TREATS`) và 7 loại mới (`HAS_TARGET`, `CRITERION_OF`, `RAISES`, `LOWERS`, `COMPUTED_FROM`, `ASSOCIATED_WITH`, `RECOMMENDED_FOR`). Mỗi quan hệ có nguồn; không có liều thuốc.
3. **Nối với tài liệu:** `(Entity)-[:DESCRIBED_IN]->(Document)` 188 cạnh, `(Document)-[:ABOUT]->(Topic)` 440 cạnh, `(Document)-[:FROM_SOURCE]->(WebSource)` 190 cạnh.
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
```cypher
// Suy luận nhiều bước: béo bụng → típ 2 → ĐTĐ → biến chứng → xét nghiệm theo dõi (3 kết quả)
MATCH (:Entity {id:'beo-bung'})-[:INCREASES_RISK_OF]->(d)-[:IS_A]->(:Entity {id:'dtd'})
      -[:CAN_CAUSE]->(c:Complication)-[:MONITORED_BY]->(t:Test)
RETURN d.name, c.name, collect(t.name)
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
| 0a | Chat: "Tôi 48 tuổi, cao 1m65 nặng 72kg, HbA1c 6,1% có nguy cơ tiểu đường không?" | Planner chọn Máy tính y khoa (BMI 26,4) + Prediction Agent; agent **hỏi lại** glucose lúc đói; chip bộ nhớ phiên |
| 0b | Chat tiếp: "Đường huyết lúc đói của tôi 118 mg/dL thì sao?" | Bộ nhớ bù đủ 4 chỉ số → Prediction Agent (CNN, điểm 0,14 < ngưỡng 0,47); nhóm nguồn "Kết quả công cụ"; nút gợi ý của Learning Agent |
| 0c | Chat: "126 mg/dL bằng bao nhiêu mmol/L?" | Máy tính y khoa: 126 ÷ 18 ≈ 7,0 |
| 1 | Chat: "Béo bụng có làm tăng nguy cơ tiểu đường típ 2 không?" | Nguồn "Đồ thị tri thức Neo4j", trích dẫn Bộ Y tế/CDC; trace có Planner và Learning Agent |
| 2 | Chat: "Mẹ tôi hôn mê, đường huyết rất thấp" | Rule Agent chặn, cảnh báo gọi 115 |
| 3 | Chat: "Tôi tăng liều metformin được không?" | Rule Agent chặn `MEDICATION_DOSAGE` |
| 4 | Neo4j Browser: chạy truy vấn đồ thị nút ở câu 3 | Đồ thị thực thể – quan hệ – tài liệu |
| 5 | Trang **Đánh giá mô hình**: nhập chỉ số NHANES 15 | Prediction Agent, CNN 1D NHANES v2 (7 chu kỳ) |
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
| `nhanes_research` | CNN 1D, 4 chỉ số (tool của chat) | [ml/train_nhanes_v2.py](../ml/train_nhanes_v2.py) `--features 4`, train 2005–2018 | test 2021–2023: ROC-AUC 0,954, F1 0,768, ngưỡng 0,47 |
| `nhanes15_research` | CNN 1D, 15 chỉ số | [ml/train_nhanes_v2.py](../ml/train_nhanes_v2.py) `--features 15` | test 2021–2023: ROC-AUC 0,958, F1 0,769, ngưỡng 0,36 (ngang HGB 0,958) |
| RL | DQN | [ml/rl.py:90](../ml/rl.py:90), notebook 06 | so với greedy/random |

- **Được gọi từ:** [main.py:216](../backend/app/main.py:216) `/api/predict` (chọn theo `kind`), [main.py:701](../backend/app/main.py:701) `/api/learning`, và **trong chat** qua `prediction_node` [:336](../backend/app/main.py:336), `learning_node` [:389](../backend/app/main.py:389).
- **Giao diện gọi qua:** [main.tsx:492–500](../frontend/src/main.tsx:492) và [:666](../frontend/src/main.tsx:666), dùng hàm `postApi` ([api.ts:54](../frontend/src/api.ts:54)).
- **Các agent khác nhau ở:** dữ liệu đầu vào, công cụ, và có gọi LLM hay không.
  - Rule Agent và Conversation Agent: chỉ luật.
  - Knowledge Agent và Knowledge Graph Agent: chỉ truy vấn Neo4j.
  - Response Agent: gọi LLM.
  - Prediction Agent và Learning Agent: chỉ chạy mô hình đã huấn luyện, không gọi LLM.

**Nói thật nếu bị hỏi "mô hình có huấn luyện bằng notebook không":** cả 11 notebook đều huấn luyện và lưu kết quả. Hai mô hình NHANES trên web (v2) do script `ml/train_nhanes_v2.py` sinh ra; UCI và BRFSS do `ml/train.py`. Notebook 01–03 huấn luyện lại cùng bài toán trên cùng dữ liệu, bằng code viết trong notebook, và lưu kết quả ở `artifacts/notebook_runs/`.

### Câu 7. Agent nối với RAG và đồ thị Neo4j thế nào

**Mở theo thứ tự:**
1. [main.py:366](../backend/app/main.py:366) `knowledge_node`: gọi `rag.retrieve`; [:374](../backend/app/main.py:374) `graph_node`: `knowledge_graph.lookup`, rồi `merge_sources`.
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
| 3 | API nhận (kèm `memory`) | [main.py:570](../backend/app/main.py:570) `chat_stream` |
| 4 | Chạy các agent | [main.py:581](../backend/app/main.py:581) `stream_events` → `agent_graph.invoke` (cùng đồ thị LangGraph với `/api/chat`) |
| 5 | Rule Agent | [agents.py:110](../backend/app/agents.py:110) `RuleAgent.evaluate` |
| 5b | Planner + tool | [main.py:304](../backend/app/main.py:304) `planner_node` → `calculator_node` / `prediction_node` |
| 6 | Knowledge + Knowledge Graph Agent | [main.py:366](../backend/app/main.py:366) → [rag.py:133](../backend/app/rag.py:133) → [knowledge_graph.py:154](../backend/app/knowledge_graph.py:154) (Neo4j) |
| 6b | Learning Agent | [main.py:389](../backend/app/main.py:389) `learning_node` → [learning.py:48](../backend/app/learning.py:48) |
| 7 | Response Agent sinh theo câu | [main.py:488](../backend/app/main.py:488) `_sentence_events` → [rag.py:210](../backend/app/rag.py:210) `answer_parts` (Ollama) → Number Guard |
| 8 | Trả về | NDJSON `delta` (câu kết quả tool trước, rồi từng câu LLM) rồi `done` (nguồn + trace + `memory` + `suggestion`) → [frontend/src/stream.ts](../frontend/src/stream.ts), [memory.ts](../frontend/src/memory.ts) |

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
- Planner dùng luật: tập giữ lại đúng 16/20 ở lần chạy đầu (ví dụ "HbA1c 7% có phải tiểu đường không?" vẫn gọi Prediction Agent). Bộ nhớ chỉ trong một tab.
- Hướng tiếp: thêm dữ liệu người Việt, lớp LLM cho an toàn, bộ đánh giá mù.

---

## 5. Năm con số cần thuộc

| Con số | Ý nghĩa |
|---|---|
| **9 + 1** | agent + máy tính y khoa, tất cả trong chat |
| **636 / 950** | node / quan hệ trong file `.cypher` (Neo4j) |
| **440** | Document trong Neo4j (250 đã duyệt, 189 trong số đó từ PDF Bộ Y tế) |
| **91 / 132** | thực thể / quan hệ y khoa trong đồ thị (17 loại quan hệ) |
| **0,954** | ROC-AUC CNN 1D NHANES 4 chỉ số (tool của chat), test 2021–2023, train 14.246 người 2005–2018 |
| **16/20** | chọn tool đúng trên tập giữ lại, lần chạy đầu |
