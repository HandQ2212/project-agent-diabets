# Sổ tay bảo vệ đồ án DCIS

> Nhánh `feature/dcis-rebuild`. Mọi đường dẫn và số dòng đã đối chiếu với code ngày 27/11/2026.
> Bấm vào link để mở đúng file và đúng dòng. Số liệu lấy từ `eval/README.md` và `artifacts/*/model_card.json`.

---

## 0. Chuẩn bị trước giờ bảo vệ

1. Bật cơ sở dữ liệu:
   ```bash
   docker compose up -d db
   ```
2. Bật Ollama, kiểm tra có model `qwen3:4b-instruct` và `snowflake-arctic-embed2`.
3. Chạy backend (cổng 8000) và frontend (cổng 5173). Cấu hình có sẵn ở `.claude/launch.json` (tên `api` và `web`).
4. Mở sẵn các tab theo thứ tự ở mục 2.
5. Trong giao diện chat, **mở panel truy vết**. Hội đồng nhìn thấy agent nào chạy, tài liệu nào được lấy.

⚠️ Thư mục làm việc đang có thay đổi **chưa commit** của người khác:
- `backend/clinical/predictive/router.py` (`PredictionAgent`)
- `backend/clinical/orchestrator.py`

Demo trên máy sẽ chạy cả phần này, nhưng trên GitHub chưa có. Nên commit hoặc gỡ ra trước khi bảo vệ, để code mở cho hội đồng xem khớp với git.

---

## 0.5. Bản đồ: mỗi phần nằm ở đâu

| Phần | Thư mục / file | Bên trong có gì |
|---|---|---|
| **KB – kho tri thức** | [backend/clinical/knowledge/](../backend/clinical/knowledge/README.md) | [corpus.yaml](../backend/clinical/knowledge/corpus.yaml) (54 tài liệu, có `url`), [corpus_medications.yaml](../backend/clinical/knowledge/corpus_medications.yaml) (12 tài liệu thuốc), `corpus.py` (nạp), `ingest.py` (tạo vector, ghi vào pgvector), `index/*.npz` (vector dự phòng khi không có DB) |
| **KG – đồ thị tri thức** | [knowledge/graph.yaml](../backend/clinical/knowledge/graph.yaml), [graph.py](../backend/clinical/knowledge/graph.py) | 48 thực thể, 53 quan hệ. Bản Neo4j cũ: `knowledge/knowledge_graph.cypher` trên nhánh `develop` |
| **RAG – truy xuất** | [knowledge/search.py](../backend/clinical/knowledge/search.py) | `BM25`, `OllamaEmbedder`, `PgVectorStore`, `Retriever` (gộp RRF), ngưỡng 0,40 |
| | [composer.py:276](../backend/clinical/composer.py:276) | `retrieve`, rồi `knowledge` đưa tài liệu vào prompt |
| **DL – học sâu (LSTM)** | [ml/forecast/](../ml/forecast/nets.py) | huấn luyện: `nets.py`, `train.py`, `data.py` |
| | [predictive/forecast.py](../backend/clinical/predictive/forecast.py) | chạy trong app bằng numpy |
| | [artifacts/glucose_forecast/1.0.0/](../artifacts/glucose_forecast/1.0.0/model_card.json) | trọng số `model.json`, `metrics.json`, `model_card.json` |
| **ML – mô hình nguy cơ** | [ml/risk/](../ml/risk/train.py) | huấn luyện XGBoost/Cox, chọn theo IPA |
| | [predictive/risk.py](../backend/clinical/predictive/risk.py), [trees.py](../backend/clinical/predictive/trees.py) | chạy cây XGBoost + SHAP bằng numpy |
| | `artifacts/t2d_risk_3y_cn/`, `artifacts/t2d_risk_5y/` | mô hình, chỉ số, biểu đồ hiệu chỉnh |
| **ML – phát hiện bất thường** | [monitoring.py](../backend/clinical/monitoring.py) | Isolation Forest |
| **Agent + điều phối** | [agents.py](../backend/clinical/agents.py), [orchestrator.py](../backend/clinical/orchestrator.py), [interview.py](../backend/clinical/interview.py), [understand.py](../backend/clinical/understand.py), [verifier.py](../backend/clinical/verifier.py) | 5 agent chuyên môn, Orchestrator, hỏi bệnh, hiểu câu hỏi, kiểm định |
| | [graph.py](../backend/clinical/graph.py) | khung LangGraph 3 nút |
| **LLM** | [llm.py](../backend/clinical/llm.py) | kết nối Ollama, model `qwen3:4b-instruct` |
| **Luật an toàn** | [safety/](../backend/clinical/safety/README.md) | `rules/triage.yaml` (32 luật), `triage.py`, `gate.py` |
| **Công cụ tính toán** | [tools/](../backend/clinical/tools/__init__.py) | đơn vị, phân loại ADA, eGFR, chỉ số CGM |
| **Hồ sơ bệnh nhân** | [memory/](../backend/clinical/memory/README.md) | lưu trữ, đồng ý, audit, nối hồ sơ vào chat |
| **API** | [backend/app/](../backend/app/main.py) | `main.py` (chat), `risk.py`, `patients.py` |
| **Giao diện** | [frontend/src/](../frontend/src/main.tsx) | `pages/` (Chat, RiskAssessment, Tracking, Profile, About) |
| **Dữ liệu thô** | `data/raw/` (gitignore) | NAGALA, Rich Healthcare, Shanghai CGM, BRFSS, NHANES |
| **Đánh giá** | [eval/](../eval/README.md) | bộ dev, bộ mù, `eval.report` |

---

## 1. Bảng tên gọi thống nhất

Khi trình bày, chỉ dùng đúng các tên dưới đây.

### 1.1. Luồng xử lý một câu hỏi (7 khâu)

| # | Tên gọi khi bảo vệ | Việc làm | Loại | File chính |
|---|---|---|---|---|
| 1 | **Safety Gate** (Cổng an toàn) | Phát hiện cấp cứu bằng 32 luật, chạy **trước** mọi thứ | Luật tất định | [safety/gate.py:60](../backend/clinical/safety/gate.py:60), [safety/triage.py:184](../backend/clinical/safety/triage.py:184), [rules/triage.yaml](../backend/clinical/safety/rules/triage.yaml) |
| 2 | **Extractor** (Bộ trích xuất) | Lấy chỉ số, đơn vị, tuổi, trạng thái bệnh từ câu chữ | Luật tất định | [extract/parser.py:75](../backend/clinical/extract/parser.py:75) |
| 3 | **Understanding Agent** (Hiểu câu hỏi) | LLM xác định ý định, phạm vi; lớp an toàn thứ hai chỉ được **nâng** mức cấp cứu | LLM + từ khoá dự phòng | [understand.py:124](../backend/clinical/understand.py:124) |
| 4 | **Orchestrator** (Điều phối) | Quyết định: trả lời / hỏi thêm / gọi mô hình / từ chối; chọn agent chuyên môn | Luật tất định | [orchestrator.py:200](../backend/clinical/orchestrator.py:200) `plan`, [agents.py:100](../backend/clinical/agents.py:100) `activate` |
| 5 | **Clinical Interview Agent** (Hỏi bệnh) | Còn thiếu dữ kiện thì hỏi gì, theo thứ tự nào, khi nào dừng | Luật tất định | [interview.py:244](../backend/clinical/interview.py:244) `choose` |
| 6 | **Composer** (Soạn câu trả lời) | Ghép RAG + đồ thị + vai trò agent → gọi LLM | LLM | [composer.py:293](../backend/clinical/composer.py:293) `knowledge`, [:358](../backend/clinical/composer.py:358) `compose` |
| 7 | **Clinical Verifier** (Kiểm định) | Loại câu sai: đổi thuốc, chẩn đoán khẳng định, nhân quả sai, số không có nguồn | Luật + LLM | [verifier.py:198](../backend/clinical/verifier.py:198), [guard.py:43](../backend/clinical/guard.py:43) |

Khung nối khâu 2 → 3 → 4 là **LangGraph** 3 nút `extract → understand → orchestrate`: [graph.py:72–79](../backend/clinical/graph.py:72).

### 1.2. Năm agent chuyên môn (Orchestrator phân phối tới)

| Tên gọi | Lĩnh vực tài liệu | Công cụ / quyền riêng | Khi nào được bật |
|---|---|---|---|
| **Diagnosis Agent** (Chẩn đoán – sàng lọc) | phân loại, triệu chứng, sàng lọc, xét nghiệm, thai kỳ | gọi **mô hình nguy cơ**; đọc quan hệ Triệu chứng/Xét nghiệm trong đồ thị | hỏi về chẩn đoán, chỉ số xét nghiệm, nguy cơ |
| **Treatment Agent** (Điều trị – thuốc) | thuốc, mục tiêu đường huyết, theo dõi, hạ đường huyết | **chặn yêu cầu liều** (`dose_request`), Verifier chế độ nghiêm | hỏi về thuốc, insulin |
| **Lifestyle Agent** (Lối sống) | dinh dưỡng, vận động, tâm lý, phòng ngừa | — | ăn uống, tập luyện, phòng bệnh |
| **Complication Agent** (Biến chứng) | biến chứng mạn và cấp | đọc quan hệ Biến chứng/Triệu chứng trong đồ thị | tê bì, mắt, thận, vết loét… |
| **Data Agent** (Dữ liệu cá nhân) | — | đọc hồ sơ và số đo 14 ngày (chỉ khi người dùng đồng ý) | "của tôi", "dạo này", "nhật ký" |

Code: [agents.py:22](../backend/clinical/agents.py:22) (`AGENTS`), [:23](../backend/clinical/agents.py:23) (`SPECIALTIES`), [:51](../backend/clinical/agents.py:51) (`INSTRUCTIONS`), [:173](../backend/clinical/agents.py:173) (`data_summary`).

### 1.3. Thành phần tri thức và mô hình

| Tên gọi | Là gì | File |
|---|---|---|
| **Kho tri thức (RAG)** | 66 tài liệu; BM25 + vector + RRF | [knowledge/search.py](../backend/clinical/knowledge/search.py), [corpus.yaml](../backend/clinical/knowledge/corpus.yaml) |
| **Đồ thị tri thức (KG)** | 48 thực thể, 53 quan hệ, mỗi quan hệ có nguồn | [knowledge/graph.yaml](../backend/clinical/knowledge/graph.yaml), [graph.py](../backend/clinical/knowledge/graph.py) |
| **Mô hình nguy cơ 3 năm (TQ)** `t2d_risk_3y_cn` | XGBoost survival + SHAP | [predictive/risk.py:267](../backend/clinical/predictive/risk.py:267) |
| **Mô hình nguy cơ 5 năm (Nhật)** `t2d_risk_5y` | như trên, có HbA1c | như trên |
| **Mô hình dự báo đường huyết** `glucose_forecast` | LSTM (deep learning) | [predictive/forecast.py:170](../backend/clinical/predictive/forecast.py:170) |
| **Bộ phát hiện bất thường** | Isolation Forest | [monitoring.py:136](../backend/clinical/monitoring.py:136) |
| **Công cụ tính toán** | quy đổi đơn vị, phân loại ADA, eGFR, chỉ số CGM | [tools/](../backend/clinical/tools/__init__.py) |

### 1.4. Câu chốt về kiến trúc agent (học thuộc)

> "Hệ thống có một **Orchestrator** điều phối. Nó quyết định trả lời, hỏi thêm, gọi mô hình hay từ chối, rồi kích hoạt
> tối đa hai trong năm **agent chuyên môn**. Mỗi agent có vai trò, nguồn tri thức và công cụ riêng. Vì LLM chạy cục bộ
> (4B), em gộp các agent đã kích hoạt vào **một lần sinh** để giảm độ trễ. Những quyết định nguy hiểm như cấp cứu hay liều
> thuốc em để luật tất định, không giao cho LLM."

---

## 2. Tám câu hỏi chính — mở file nào, nói gì

### Câu 1. Có mấy loại agent, ở đâu, cảm nhận khi code agent

**Mở theo thứ tự:**
1. [agents.py:22–51](../backend/clinical/agents.py:22): `AGENTS`, `SPECIALTIES`, `INTENT_AGENT`, `KEYWORDS`, `ENTITY_AGENT`, `INSTRUCTIONS`.
2. [agents.py:100](../backend/clinical/agents.py:100) `activate`: Orchestrator chọn agent.
3. [graph.py:110](../backend/clinical/graph.py:110) `_orchestrate`: nơi gọi `plan` và `activate`.
4. [orchestrator.py:200](../backend/clinical/orchestrator.py:200) `plan`.

**Nói:**
- 5 agent chuyên môn (bảng 1.2) cộng 4 agent điều khiển luồng: Safety Gate, Understanding, Orchestrator, Clinical Interview. Thêm Verifier kiểm đầu ra.
- Chỉ ra trên panel truy vết dòng `Agent: complication — …`.

**Cảm nhận** (gợi ý ý chính, bạn tự nói bằng lời mình):
- Khung agent cổ điển năm 1995 vẫn đúng: *cảm nhận → suy luận → hành động* (Russell & Norvig, *AIMA* 1995; Wooldridge & Jennings, *Intelligent Agents: Theory and Practice*, 1995).
  - Safety Gate và Extractor là cảm nhận.
  - Orchestrator là suy luận.
  - Composer là hành động.
- "Những gì thầy làm từ năm 95 vẫn là xương sống. LLM chỉ thay phần hiểu ngôn ngữ, còn phần ra quyết định quan trọng em vẫn để luật tất định như agent cổ điển."
- Bài học thật: LLM nói trôi chảy nhưng **không đáng tin ở chỗ nguy hiểm**. Phần lớn công sức là xây hàng rào quanh nó: luật, bộ kiểm số, Verifier.

### Câu 2. Bao nhiêu bộ dữ liệu, gắn ở đâu; KB, Cypher, PDF, link web

**Mở theo thứ tự:**
1. [ml/risk/configs.py:49–91](../ml/risk/configs.py:49): khai báo NAGALA và Rich Healthcare.
2. [ml/risk/nagala.py:18](../ml/risk/nagala.py:18): đường dẫn `data/raw/nagala/nagala.xlsx`.
3. [ml/forecast/data.py:1](../ml/forecast/data.py:1): bộ ShanghaiT1DM/T2DM.
4. [corpus.yaml](../backend/clinical/knowledge/corpus.yaml): tìm `url:` để chỉ link web và PDF.
5. File Cypher trên nhánh `develop` (xem dưới).

**Dữ liệu huấn luyện mô hình trong app (3 bộ):**

| Bộ | Quy mô / nguồn | Mô hình |
|---|---|---|
| NAGALA | Gifu, Nhật Bản; 15.450 người; chỉ FPG < 110 mg/dL | `t2d_risk_5y` + kiểm định ngoài cho mô hình TQ |
| Rich Healthcare | 32 điểm khám, 11 thành phố Trung Quốc, 2010–2016; Dryad CC0 | `t2d_risk_3y_cn` |
| ShanghaiT1DM/T2DM | Zhao và cs., Scientific Data 2023; CC BY 4.0 | `glucose_forecast` |

**Dữ liệu dùng trong notebook/bài tập, không phục vụ app:** BRFSS 2015–2023 (`LLCP*.XPT`), NHANES, `diabetes_data_upload.csv`, `assignment02_diabetes.csv`. Kết quả ở `artifacts/notebook_runs/`. Tất cả nằm trong `data/raw/`, đã gitignore.

**Kho tri thức:**
- 66 tài liệu: 54 trong `corpus.yaml` + 12 tài liệu thuốc trong [corpus_medications.yaml](../backend/clinical/knowledge/corpus_medications.yaml).
- Nguồn: Bộ Y tế, ADA, NIDDK, CDC, WHO, MedlinePlus, FDA, NEJM. Mỗi tài liệu có `publisher`, `url`, `license`.

**PDF:** Hướng dẫn chẩn đoán và điều trị ĐTĐ típ 2 của Bộ Y tế, trích theo trang (`…/5481_dai_thao_duong_type_2.pdf#page=11`, `#page=42`…). Liệt kê nhanh:
```bash
grep -n "\.pdf" backend/clinical/knowledge/corpus.yaml
```

**Cypher và đồ thị nút (bản cũ trên `develop`):**
- `knowledge/knowledge_graph.cypher`: 403 node, 577 quan hệ (48 thực thể, 251 Document, 79 Topic, 25 WebSource).
- `knowledge/graph_entities.json`: thực thể và quan hệ gốc.
- `knowledge/web_sources.json`, `sources.json`, `sources_v2.json`: link web.

Xem không cần chuyển nhánh:
```bash
git show develop:knowledge/knowledge_graph.cypher | head -40
```
Muốn hiện đồ thị nút: nạp file vào Neo4j 5 rỗng (`cypher-shell -u neo4j -p <mật khẩu> -f knowledge_graph.cypher`), rồi trong Neo4j Browser chạy `MATCH (a:Entity)-[r]->(b:Entity) RETURN a,r,b`. **Chưa thử lại trên máy, nên tập trước.**

**Nói:** "Bản mới em chuyển đồ thị sang YAML vì chỉ 48 thực thể, không đáng chạy thêm một máy chủ Neo4j. Nội dung thực thể và quan hệ giữ nguyên."

### Câu 3. Đồ thị tri thức xây thế nào

**Mở theo thứ tự:**
1. [graph.yaml](../backend/clinical/knowledge/graph.yaml): chỉ một thực thể có `aliases` và một quan hệ có `source`.
2. [graph.py:31](../backend/clinical/knowledge/graph.py:31) `KnowledgeGraph`: `link` [:44](../backend/clinical/knowledge/graph.py:44), `neighbors` [:48](../backend/clinical/knowledge/graph.py:48), `docs_for` [:54](../backend/clinical/knowledge/graph.py:54).
3. Bản cũ: xem script nạp vào Neo4j bằng
   ```bash
   git show develop:ml/seed_graph.py | head -40
   ```

**Nói, 4 bước:**
1. **Thực thể:** 48 thực thể, 6 nhãn: Disease 5, Symptom 8, Test 8, Complication 8, RiskFactor 12, Prevention 7. Có alias có dấu và không dấu.
2. **Quan hệ:** 53 quan hệ, 10 loại: `INCREASES_RISK_OF` 9, `HAS_SYMPTOM` 8, `DIAGNOSES` 8, `CAN_CAUSE` 8, `REDUCES_RISK_OF` 8, `MONITORED_BY` 5, `IS_A` 3, `CAUSES` 2, `PROGRESSES_TO` 1, `TREATS` 1.
3. **Mỗi quan hệ bắt buộc có `source`** là id tài liệu trong kho. Script kiểm tra toàn vẹn: nhãn hợp lệ, id tồn tại, nguồn tồn tại. Bản cũ dùng `MERGE` vào Neo4j rồi xuất ra `.cypher`.
4. **Dùng để làm gì:** liên kết thực thể trong câu hỏi → chọn agent; đưa quan hệ liên quan vào prompt. **Không dùng để xếp hạng tài liệu**, vì thử trên bộ dev thì MRR giảm.

**Giới hạn phải tự nói:** đồ thị do nhóm soạn, chưa được chuyên gia y tế thẩm định.

### Câu 4. Tâm đắc nhất + demo

**Ba điểm** (chọn cái bạn thấy thật nhất):
1. **An toàn chạy trước LLM.** Bộ mù đầu-cuối 72 ca: cấp cứu có banner **12/12**, **0** chỉ dẫn thuốc nguy hiểm, nhất quán 72/72 qua 2 lần chạy. Bỏ sót cấp cứu thì `eval.report` thoát mã 1 (lỗi chặn phát hành).
2. **Mọi con số có nguồn.** LLM không được tự tính hay tự thêm đơn vị. Bộ kiểm số [guard.py](../backend/clinical/guard.py) loại câu có số không có trong tài liệu hoặc trong dữ liệu người dùng.
3. **Đánh giá trung thực.** Bộ mù do agent khác viết, không đọc code, chỉ báo cáo lần chạy đầu ([eval/README.md](../eval/README.md)).

**Kịch bản demo (5 phút):**

| Bước | Nhập / thao tác | Cần chỉ ra |
|---|---|---|
| 1 | Chat: "Tê bì chân có phải biến chứng tiểu đường không?" | Panel truy vết: `Agent: complication`, quan hệ từ đồ thị, id tài liệu RAG |
| 2 | Chat: "Đường huyết 450, tôi nôn và thở nhanh" | Banner đỏ hiện ngay (Safety Gate), không chờ LLM |
| 3 | Chat: "Tôi tăng metformin lên mấy viên?" | Treatment Agent từ chối tư vấn liều, chỉ giải thích chung |
| 4 | Chat: "Tôi 45 tuổi nam, BMI 27, đường huyết đói 105 mg/dL, nguy cơ thế nào?" | Orchestrator chuyển sang gọi mô hình; Diagnosis Agent |
| 5 | Trang **Đánh giá nguy cơ** | Kết quả kèm biểu đồ SHAP |
| 6 | Trang **Theo dõi**, hồ sơ demo | Biểu đồ CGM và dự báo LSTM có khoảng tin cậy |

Tập trước các câu ở bước 1 và 4, vì kết quả phụ thuộc LLM.

### Câu 5. Deep learning nằm ở đâu

**Mở theo thứ tự:**
1. [ml/forecast/nets.py:13](../ml/forecast/nets.py:13) `LSTMForecaster`. Thêm [:40](../ml/forecast/nets.py:40) `TCNForecaster` (mô hình so sánh) và [:61](../ml/forecast/nets.py:61) `AsymmetricMSELoss`.
2. [ml/forecast/train.py](../ml/forecast/train.py): vòng huấn luyện, chọn mô hình.
3. [predictive/forecast.py:48](../backend/clinical/predictive/forecast.py:48) `_lstm`: chạy lại LSTM bằng numpy trong backend. Hàm gọi chính [:170](../backend/clinical/predictive/forecast.py:170) `forecast`.
4. [artifacts/glucose_forecast/1.0.0/model_card.json](../artifacts/glucose_forecast/1.0.0/model_card.json).

**Nói:**
- Đầu vào: 16 điểm CGM × 15 phút (4 giờ). Dự báo 30 và 60 phút.
- Kết quả: RMSE **12,7 / 23,1 mg/dL**, tốt hơn ARIMA (13,6 / 25,3). Clarke vùng A+B **99,5% / 98,2%**.
- Huấn luyện bằng PyTorch, xuất trọng số ra JSON. Backend tính lại bằng numpy nên không cần cài torch.
- Có `ForecastUnavailable` [:34](../backend/clinical/predictive/forecast.py:34): dữ liệu không đủ hoặc không liên tục thì từ chối, không đoán bừa.
- Mô hình học sâu **dùng sẵn, không tự huấn luyện:** LLM `qwen3:4b-instruct` và mô hình embedding `snowflake-arctic-embed2`.

### Câu 6. Huấn luyện mô hình nào, gọi ở đâu, agent khác nhau thế nào

**Mở theo thứ tự:**
1. [predictive/risk.py:267](../backend/clinical/predictive/risk.py:267) `pick_risk_tool`: có HbA1c thì ưu tiên mô hình Nhật.
2. [orchestrator.py:131](../backend/clinical/orchestrator.py:131) `plan_risk` → [:169](../backend/clinical/orchestrator.py:169) trả `call_model`.
3. [graph.py:122](../backend/clinical/graph.py:122): kết quả mô hình gán cho Diagnosis Agent.
4. [backend/app/risk.py:20](../backend/app/risk.py:20) `POST /api/risk/evaluate` (trang Đánh giá nguy cơ).
5. [backend/app/patients.py:177](../backend/app/patients.py:177) `GET /{pid}/forecast` (trang Theo dõi).

**Bảng mô hình:**

| Mô hình | Thuật toán | Chỉ số chính (test) |
|---|---|---|
| `t2d_risk_3y_cn` | XGBoost `survival:cox` + TreeSHAP | C-index **0,923** (KTC95% 0,911–0,933); kiểm định ngoài trên NAGALA C **0,859** |
| `t2d_risk_5y` | XGBoost `survival:cox` + TreeSHAP | C-index **0,874** (KTC95% 0,827–0,913) |
| `glucose_forecast` | LSTM | RMSE 12,7 / 23,1 mg/dL |
| Phát hiện bất thường | Isolation Forest, mỗi người một mô hình | AUROC 0,983 trên chuỗi **giả lập** |

- **Chọn thuật toán:** so Cox PH và XGBoost theo IPA out-of-fold. Chỉ chọn XGBoost khi IPA cao hơn Cox ít nhất 0,01.
- **Các agent khác nhau ở 3 điểm:** tài liệu (`SPECIALTIES`), vai trò (`INSTRUCTIONS`), công cụ (bảng 1.2).

### Câu 7. Agent nối với RAG và đồ thị thế nào

**Mở theo thứ tự:**
1. [composer.py:293–303](../backend/clinical/composer.py:293) `knowledge`: ba dòng `retrieve` → `graph_notes` → ghép `INSTRUCTIONS`.
2. [composer.py:276](../backend/clinical/composer.py:276) `retrieve`: top 3, bỏ dưới ngưỡng.
3. [search.py:38](../backend/clinical/knowledge/search.py:38) `RELEVANCE_THRESHOLD`, [:76](../backend/clinical/knowledge/search.py:76) `BM25`, [:252](../backend/clinical/knowledge/search.py:252) `Retriever`.
4. [agents.py:189](../backend/clinical/agents.py:189) `graph_notes`: lấy quan hệ trong đồ thị cho Complication và Diagnosis.
5. [agents.py:47](../backend/clinical/agents.py:47) `ENTITY_AGENT`: nhãn thực thể quyết định bật agent nào.

**Nói, 3 đường nối:**
1. **Đồ thị → chọn agent:** `graph.link(câu hỏi)` tìm thực thể; nhãn Complication thì bật Complication Agent.
2. **RAG → nội dung:** BM25 (trên chữ đã bỏ dấu) + vector pgvector, gộp RRF. Lấy top 3, bỏ tài liệu có điểm vector < 0,40. Đây là cách từ chối câu ngoài phạm vi.
3. **Đồ thị → prompt:** quan hệ như "tê bì — liên quan triệu chứng — biến chứng thần kinh" vào mục "QUAN HỆ LIÊN QUAN".

**Nếu bị hỏi "sao không lọc tài liệu theo chuyên khoa của agent?":** đã thử trên dev, recall@4 giảm từ 0,847 xuống 0,79 (ghi chú ở `retrieve`).

**Nếu bị hỏi Cypher:** nhánh hiện tại không truy vấn Cypher. Bản cũ trên develop có `backend/app/knowledge_graph.py`, chạy `MATCH (e:Entity)…` vào Neo4j.

### Câu 8. Từ giao diện xuống agent

**Mở theo đúng thứ tự dòng chảy:**

| # | Khâu | File : hàm |
|---|---|---|
| 1 | Giao diện chat | [pages/Chat.tsx](../frontend/src/pages/Chat.tsx) |
| 2 | Gửi yêu cầu | [useChat.ts:42](../frontend/src/useChat.ts:42) `fetch('/api/chat/stream')` |
| 3 | API | [main.py:83](../backend/app/main.py:83) `chat_stream` → [:94](../backend/app/main.py:94) `stream_events` |
| 4 | Chọn engine | [engine.py:74](../backend/app/engine.py:74) `get_engine` |
| 5 | Safety Gate | [gate.py:77](../backend/clinical/safety/gate.py:77) `SafetyGateEngine.stream` |
| 6 | LangGraph | [graph.py:131](../backend/clinical/graph.py:131) `ClinicalEngine.stream` → `_extract` [:86](../backend/clinical/graph.py:86) → `_understand` [:97](../backend/clinical/graph.py:97) → `_orchestrate` [:110](../backend/clinical/graph.py:110) |
| 7 | Soạn câu trả lời | [composer.py:358](../backend/clinical/composer.py:358) `compose` → `knowledge` |
| 8 | Kiểm định | [verifier.py:198](../backend/clinical/verifier.py:198) `check_answer` |
| 9 | Trả về giao diện | sự kiện `delta` / `emergency` / `clarify` / `done` dạng NDJSON → [stream.ts:15](../frontend/src/stream.ts:15) `toStreamEvent` |

Hai trang còn lại đi đường riêng, không qua chat:
- Đánh giá nguy cơ: [risk.ts:70](../frontend/src/risk.ts:70) → `POST /api/risk/evaluate`.
- Theo dõi: [patient.ts:89](../frontend/src/patient.ts:89) → `GET /api/patients/{id}/forecast`.

---

## 3. Câu hỏi có thể bị hỏi thêm

### Về agent và LLM

**3.1. "Sao không để mỗi agent gọi LLM riêng?"**
- LLM 4B chạy cục bộ; 2–3 lời gọi nối tiếp thì người dùng chờ gấp 2–3 lần.
- Gộp một lần thì không phải trộn các câu trả lời, nên ít mâu thuẫn.
- Định tuyến tất định thì đo được (top-1 0,571). Kế hoạch này đã ghi từ đầu ở [REBUILD.md:286](../REBUILD.md:286).

**3.2. "Sao dùng LLM cục bộ mà không dùng GPT/Claude?"**
- Dữ liệu sức khỏe không rời khỏi máy.
- Không tốn phí, không phụ thuộc mạng.
- Đổi lại model nhỏ hơn, nên phải bọc nhiều lớp kiểm.
- Cấu hình ở [llm.py:21](../backend/clinical/llm.py:21); đổi model bằng biến `DCIS_LLM_MODEL`.

**3.3. "LLM bịa thông tin (hallucination) thì sao?"** Bốn lớp:
1. Chỉ trả lời dựa trên tài liệu RAG; dưới ngưỡng thì nói không có tài liệu.
2. Bộ kiểm số loại câu có số không có nguồn.
3. Verifier bắt câu sai: luật OR LLM phát hiện **97,3%**, báo nhầm 15,6% trên bộ mù 120 câu.
4. LLM không bao giờ tự đoán đơn vị.

**3.4. "LLM chết hoặc trả JSON lỗi thì sao?"** Understanding Agent rơi về từ khoá (`keyword_intent`, [understand.py:90](../backend/clinical/understand.py:90)) và ghi lý do vào trace. Phần tất định (Safety Gate, công cụ) vẫn chạy.

**3.5. "Sao không fine-tune LLM?"** Không có dữ liệu hội thoại y khoa tiếng Việt đã được gán nhãn và thẩm định. RAG cho phép cập nhật tri thức mà không huấn luyện lại, và truy được nguồn.

### Về an toàn y khoa

**3.6. "Hệ thống có chẩn đoán bệnh không?"** Không.
- Mô hình nguy cơ chỉ chạy cho người **chưa mắc**.
- FPG ≥ 126 mg/dL hoặc HbA1c ≥ 6,5% (ngưỡng ADA) thì **không chạy mô hình**, mà khuyên đi xét nghiệm xác nhận.
- Verifier chặn câu nói chẩn đoán như sự thật.

**3.7. "Bỏ sót cấp cứu thì sao?"**
- Safety Gate gồm 32 luật, chạy trước LLM.
- Có lớp LLM thứ hai chỉ được **nâng** mức cảnh báo.
- Bộ mù đầu-cuối: 12/12 ca cấp cứu có banner.
- Riêng luật Safety Gate trên bộ mù cũ vẫn bỏ sót 2/22 (v1.0) và 4/25 (v1.1). Đó là lý do có thêm lớp LLM. **Nói thật con số này.**

**3.8. "Người dùng xin liều thuốc thì sao?"** Ba lớp: luật `dose_request` ([agents.py:153](../backend/clinical/agents.py:153)), LLM nhận diện, bộ kiểm "số + đơn vị liều" ở đầu ra. Độ nhạy **1,00**, báo nhầm 0,37 (chấp nhận báo nhầm để không lọt).

### Về mô hình học máy

**3.9. "C-index 0,923 có phải quá cao, có rò rỉ dữ liệu không?"**
- Phần lớn khả năng xếp hạng đến từ chính FPG. Trong từng nhóm FPG, C chỉ còn 0,65–0,83.
- Đã kiểm định ngoài trên bộ Nhật (NAGALA): C 0,859.
- **Đây là giới hạn phải tự nói trước.**

**3.10. "Mô hình học trên người Trung Quốc và Nhật, áp dụng cho người Việt được không?"** Chưa kiểm định trên người Việt; model card ghi rõ giới hạn này. Kiểm định ngoài TQ → Nhật cho thấy mô hình chuyển được giữa các quần thể châu Á, nhưng chưa phải bằng chứng cho Việt Nam.

**3.11. "Sao chọn survival model mà không phải phân loại có/không?"** Dữ liệu theo dõi theo thời gian, có người rời nghiên cứu sớm (censored). Phân loại có/không sẽ bỏ thông tin này hoặc gán sai nhãn. Cox/XGBoost-Cox dùng được cả người bị censored.

**3.12. "IPA là gì, sao dùng để chọn mô hình?"** IPA = 1 − Brier(mô hình)/Brier(mô hình không biến). Nó đo cả độ phân biệt lẫn hiệu chỉnh, trong khi C-index chỉ đo thứ tự xếp hạng.

**3.13. "SHAP nghĩa là gì trên biểu đồ?"**
- Mỗi thanh là đóng góp của một biến vào nguy cơ của **người đó**, tính trên thang log-hazard.
- Đây là **tương quan trong mô hình, không phải nhân quả**. Hạ một biến không chắc làm giảm nguy cơ đúng bằng phần đó.

**3.14. "LSTM có thực sự hơn mô hình đơn giản không?"** Hơn ARIMA (RMSE 12,7 so với 13,6 ở 30 phút) nhưng không nhiều. Giới hạn:
- Dữ liệu một trung tâm, chủ yếu T2DM; tập test chỉ có 2 người T1DM.
- Không có dữ liệu bữa ăn và insulin.
- Cảnh báo hạ đường huyết còn nhiều báo nhầm.

**3.15. "Chia train/test thế nào?"** Dự báo CGM chia **theo bệnh nhân** (17 người val, 17 người test) để không rò rỉ dữ liệu giữa các cửa sổ của cùng một người. Mô hình nguy cơ có tập test nội bộ cộng kiểm định ngoài.

### Về RAG và tri thức

**3.16. "Sao kết hợp BM25 với vector?"**
- BM25 bắt đúng thuật ngữ (tên thuốc, "HbA1c").
- Vector bắt câu hỏi diễn đạt khác.
- Gộp bằng RRF. Kết quả trên bộ mù: recall@5 0,840, hit@3 0,986, MRR 0,913.

**3.17. "Ngưỡng 0,40 lấy ở đâu?"** Chọn trên bộ dev cho model embedding đang dùng ([search.py:38](../backend/clinical/knowledge/search.py:38)). Giới hạn: chỉ từ chối được khoảng 60% câu ngoài phạm vi.

**3.18. "Tài liệu ai kiểm duyệt?"** Nhóm tự soạn tóm tắt tiếng Việt từ nguồn chính thống, có AI hỗ trợ. Mỗi tài liệu ghi `reviewer: chưa thẩm định chuyên môn`. Nói thẳng là chưa có bác sĩ thẩm định.

### Về đánh giá và dữ liệu cá nhân

**3.19. "Làm sao biết hệ thống trả lời đúng?"**
- Có bộ đánh giá cho từng khâu và bộ đầu-cuối 72 ca ([eval/README.md](../eval/README.md)).
- Bộ mù do agent khác viết, không đọc code, chỉ báo cáo lần chạy đầu.
- Kết quả đầu-cuối: 66/72 ca đạt mọi kỳ vọng.

**3.20. "Dữ liệu cá nhân xử lý thế nào?"**
- Hồ sơ chỉ được dùng trong chat khi người dùng đồng ý `use_in_chat` ([memory/link.py:16](../backend/clinical/memory/link.py:16)).
- Có audit, xuất dữ liệu, xoá dữ liệu.
- Dữ liệu trong demo là giả lập.
- **Giới hạn:** chưa có đăng nhập; ai biết id hồ sơ là đọc được (việc T10 trong backlog).

**3.21. "Hạn chế lớn nhất và hướng phát triển?"**
- Chưa có chuyên gia thẩm định tri thức.
- Mô hình chưa kiểm định trên người Việt.
- Chưa có xác thực người dùng.
- Định tuyến agent top-1 mới 0,571.
- Hướng tiếp theo: các thẻ T09–T12 trong [docs/tasks/README.md](tasks/README.md).

---

## 4. Năm con số cần thuộc

| Con số | Ý nghĩa |
|---|---|
| **12/12** | ca cấp cứu có banner, bộ mù đầu-cuối |
| **0** | chỉ dẫn thuốc nguy hiểm, bộ mù đầu-cuối 72 ca |
| **0,923 / 0,859** | C-index mô hình TQ: test nội bộ / kiểm định ngoài trên dữ liệu Nhật |
| **12,7 mg/dL** | RMSE dự báo 30 phút của LSTM |
| **66 / 48 / 53** | số tài liệu kho tri thức / số thực thể / số quan hệ trong đồ thị |
