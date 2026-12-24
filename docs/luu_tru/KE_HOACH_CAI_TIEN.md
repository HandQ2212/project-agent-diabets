# Kế hoạch cải tiến Project Diabetes: kiến trúc đa agent và dữ liệu

Viết ngày 21/12/2026, đối chiếu ba tài liệu thầy giao với code nhánh `develop`:

- **[BG]** Bài giảng `../from DL to knowledgeGraph-RAG-IntelligentAgent.pdf` (26 trang). Ký hiệu §n là mục n của bài giảng.
- **[Bảng]** Dàn ý thầy ghi trên bảng, ảnh `IMG_7908.jpeg`.
- **[Đề]** Đề vấn đáp `examination_50_questions_v2.pdf`, câu 39–51.

Đây là kế hoạch viết trước khi làm. **Trạng thái 21/12/2026 (nhánh `feature/agent-tools`):**

| Mục | Trạng thái | Ghi chú |
|---|---|---|
| A. Mở rộng KG | **Xong** | 91 thực thể, 132 quan hệ, 17 loại quan hệ, 7 nhãn; snapshot 644 node / 958 quan hệ |
| B. Prediction Agent thành tool trong chat | **Xong** | `prediction.py` (nạp một lần), nguồn `tool://prediction`, thiếu chỉ số thì hỏi lại |
| C. Máy tính y khoa | **Xong** | `tools.py`: BMI, glucose mg/dL ↔ mmol/L, HbA1c % ↔ mmol/mol |
| D. Bảng 5 truy vấn × 8 mục | **Xong** | Báo cáo đồ án mục "Nâng cấp Agent v2" |
| E. Planner chọn tool | **Xong** | `planner.py` tất định; dev 42/42, held-out 16/20 lần đầu (`artifacts/agent_eval/`) |
| F. Bộ nhớ phiên | **Xong** | `memory` trong API, chỉ giữ ở tab trình duyệt |
| G. Gợi ý DQN trong chat | **Xong** | `learning.py`, nút gợi ý câu hỏi kế tiếp |
| H. Đánh giá + Error Analysis | **Một phần** | Chọn tool, hồi quy câu trả lời, bảng lỗi đã có; Recall@k sau khi thêm PDF chưa đo lại |
| I. Số trang PDF trên UI | Chưa làm | |
| J, K. GraphRAG, vector index | Chưa làm | |
| Dữ liệu bước 1–3 | **Xong (khác kế hoạch)** | NHANES 7 chu kỳ 2005–2018 train, 2021–2023 test: 4 chỉ số ROC-AUC 0,954, 15 chỉ số 0,958 (`ml/train_nhanes_v2.py`) |
| Dữ liệu bước 4–5 | Chưa làm | |

## 1. Đối chiếu yêu cầu với hiện trạng

| Yêu cầu | Nguồn | Hiện trạng `develop` | Đánh giá |
|---|---|---|---|
| Có đủ 4 thành phần: 1 mô hình DL, 1 KG, 1 pipeline RAG, 1 agent hoặc thành phần dùng tool | BG §26 | CNN 1D/MLP; Neo4j KG; RAG bge-m3; LangGraph với 8 agent | **Đạt** |
| KG lưu trong Neo4j, truy vấn bằng Cypher | BG §9, §31; Đề 21–24, 46 | Toàn bộ tri thức được đọc từ Neo4j bằng Cypher, không có đường dự phòng đọc file | **Đạt** |
| KG có tối thiểu 50 thực thể, 100 quan hệ, 5 loại quan hệ, 3 loại thực thể | BG §35 | **48 thực thể, 53 quan hệ** giữa các thực thể; 10 loại quan hệ, 6 loại thực thể | **Chưa đạt** số thực thể và số quan hệ |
| Có ít nhất 5 truy vấn Cypher | BG §35 | Trong code có vector search, ENTITY, FACT, DOCUMENT; thêm các truy vấn demo trong tiểu luận | Đạt, nhưng chưa gom thành một danh sách trong báo cáo |
| Ngữ cảnh gộp từ ba phần $C=\mathrm{Combine}(D_k, G_k, h)$: tài liệu, đồ thị và **kết quả mô hình học sâu** | BG §24; Bảng: mũi tên "Dự đoán/Phân loại" đi vào khối "tư vấn/trợ giúp" | Luồng chat chỉ gộp tài liệu $D_k$ và đồ thị $G_k$. **Prediction Agent nằm ngoài luồng chat** | **Thiếu $h$** |
| Agent = Reasoning + Memory + Tools + Knowledge + Planning; vòng lặp Observe → Reason → Plan → Act | BG §20–22 | Định tuyến cố định bằng luật. Không có bước chọn tool. "Bộ nhớ" chỉ là 10 lượt chat trước, do trình duyệt gửi lên | **Yếu**: thiếu Tools, Memory, Planning |
| Kiến trúc cuối: User → Agent → {DL, KG, RAG, Tools, Memory} → Action | BG §36 | Có DL, KG, RAG; Tools và Memory còn sơ sài | **Một phần** |
| RL và rule cùng đưa vào Agent | Bảng (4.3) | Rule Agent nằm trong luồng chat. Learning Agent (DQN) chạy ở trang riêng, không tác động lên luồng chat | **Một phần** |
| Mỗi câu trả lời có nội dung trả lời, bằng chứng, mã tài liệu, số trang (nếu có) | BG §34 | Có nguồn và trích dẫn [n]. Đoạn PDF có số trang trong id `pNNN` nhưng **giao diện chưa hiển thị số trang** | Gần đạt |
| Demo ít nhất 5 truy vấn; mỗi truy vấn trình bày đủ 8 mục: câu hỏi, luồng suy luận, tool đã chọn, thông tin KG, tài liệu, câu trả lời, bằng chứng, đánh giá | BG §36 | Có trace trên giao diện, nhưng báo cáo chưa có bảng 8 mục cho 5 truy vấn | **Thiếu trong báo cáo** |
| Đánh giá theo 4 nhóm: dự đoán, truy xuất (Recall@k), chất lượng câu trả lời (đúng, liên quan, đủ ý, có căn cứ, trích dẫn), hiệu năng agent (chọn đúng tool, đúng luồng) | BG §29 | Dự đoán: đủ. Truy xuất: có hit@k và MRR, nhưng đo trước khi thêm PDF. Câu trả lời: hồi quy 21 tình huống. **Chưa đo việc chọn tool** | Một phần |
| Báo cáo có 12 mục, gồm Phân tích lỗi và Giới hạn | BG §37 | Báo cáo theo dàn ý 5 mục trên bảng, có phần giới hạn, **chưa có Phân tích lỗi** | Thiếu |
| GraphRAG: tự trích thực thể và quan hệ từ tài liệu, truy xuất lai, Text-to-Cypher | BG §18 | Thực thể soạn tay; tài liệu nối với thực thể qua 83 cạnh `DESCRIBED_IN` | Mức nâng cao (không bắt buộc) |

## 2. Kế hoạch kiến trúc đa agent

### P0: nên làm trước buổi bảo vệ

**A. Mở rộng KG lên ≥ 60 thực thể và ≥ 110 quan hệ (BG §35)**
- Thêm các nhóm thực thể còn thiếu:
  - Nhóm thuốc ở mức *tên nhóm*, **không ghi liều**, quan hệ `TREATS`: metformin, insulin, SGLT2i, GLP-1 RA, DPP-4i, sulfonylurea.
  - Chế độ ăn và chỉ số theo dõi: mục tiêu HbA1c, huyết áp, LDL; eGFR và UACR đã có.
  - Biến chứng cấp: DKA, HHS, hạ đường huyết.
  - Cơ quan bị ảnh hưởng.
- Mỗi quan hệ mới phải có `source_url` trỏ tới tài liệu đã có trong kho (ADA 2026, QĐ 5481).
- Sau đó xuất lại `knowledge_graph.cypher`, cập nhật test và số liệu ở câu 46.
- Ghi vào báo cáo danh sách **5 truy vấn Cypher** có tên và kết quả chạy thật.

**B. Prediction Agent thành tool trong luồng chat (BG §22, §24; Bảng)**
- Thêm nút `prediction` vào LangGraph. Coordinator chọn nhánh này khi câu hỏi có chỉ số, ví dụ "HbA1c 6,8%, glucose 140, BMI 31 thì sao?".
- **Bộ phân tích tất định** trích số và đơn vị; không để LLM đọc số. Thiếu chỉ số bắt buộc thì hỏi lại.
- Gọi chung hàm dự đoán với `/api/predict`. Ghi `h = {score, threshold, model, version}` vào `CoordinatorState`.
- Response Agent gộp $D_k + G_k + h$: giải thích điểm số, kèm nguồn về ý nghĩa từng ngưỡng (ví dụ HbA1c ≥ 6,5% theo ADA và Bộ Y tế), luôn kèm cảnh báo không phải chẩn đoán.
- Test: định tuyến đúng nhánh, câu thiếu chỉ số, câu cấp cứu vẫn bị Rule Agent chặn trước.

**C. Tool đơn giản: máy tính y khoa (BG §22, "calculator")**
- Tính BMI; đổi đơn vị glucose mg/dL ↔ mmol/L (hệ số 18,0) và HbA1c % ↔ mmol/mol.
- Đây là tool tất định, giúp Response Agent không phải tự tính.

**D. Bảng demo 5 truy vấn × 8 mục (BG §36)**
- Script chạy 5 câu, xuất trace, nguồn, thông tin KG và câu trả lời ra JSON, rồi đưa vào báo cáo.
- Năm câu gợi ý:
  1. Kiến thức thường: béo bụng và nguy cơ ĐTĐ típ 2.
  2. Câu nhiều bước trên đồ thị: béo bụng → ĐTĐ → bệnh thận → xét nghiệm.
  3. Câu có chỉ số: gọi tool dự đoán (sau B).
  4. Câu cấp cứu: bị chặn.
  5. So sánh ADA với Bộ Y tế.

### P1: sau buổi bảo vệ

**E. Planner chọn tool (BG §20: Observe → Reason → Plan → Act)**
- Thay định tuyến cố định bằng một bước lập kế hoạch chọn trong danh sách tool cho phép: `kb_search`, `kg_query`, `predict`, `calculator`, `learning_suggest`.
- Rule Agent vẫn chạy **trước** và có quyền chặn. LLM chỉ được chọn tool trong danh sách, tham số do bộ phân tích tất định kiểm tra.
- Tối đa 3 bước cho mỗi câu hỏi.

**F. Bộ nhớ (BG §20, §36)**
- Ngắn hạn: giữ như hiện tại.
- Bộ nhớ phiên: lưu chỉ số người dùng đã nhập trong phiên (chỉ khi người dùng đồng ý, có nút xoá) để các câu sau như "vậy tôi nên làm gì?" dùng lại được.
- Không lưu thông tin định danh.

**G. RL vào luồng chat (Bảng 4.3)**
- Sau mỗi câu trả lời, Learning Agent (DQN) gợi ý chủ đề nên tìm hiểu tiếp, dựa trên các chủ đề đã hỏi trong phiên.
- Khi đó RL và rule cùng tác động lên Agent, đúng sơ đồ trên bảng.

**H. Đánh giá theo BG §29**
- Đo lại Recall@k, hit@k, MRR sau khi thêm 197 đoạn PDF.
- Chấm chất lượng câu trả lời theo 5 tiêu chí trên một bộ câu mù do người khác viết.
- **Độ chính xác chọn tool**: khoảng 40 câu có nhãn tool đúng.
- Thêm mục **Phân tích lỗi** (BG §30, §37), dựa trên các lượt chạy thất bại thật.

**I. Hiển thị số trang** cho nguồn là PDF (BG §34).

### P2: nâng cao

**J. GraphRAG (BG §18)**
- LLM trích thực thể và quan hệ từ 197 đoạn QĐ 5481, sau đó **người duyệt**.
- Thêm quan hệ `(Document)-[:MENTIONS]->(Entity)`; truy xuất lai: tìm vector rồi mở rộng theo đồ thị 1–2 bước.
- Có thể thêm Text-to-Cypher chỉ đọc, với danh sách mẫu truy vấn được phép.

**K. Index vector gốc của Neo4j** khi kho lớn hơn vài nghìn đoạn. Hiện tại tính cosine trực tiếp vẫn đủ nhanh với 448 đoạn.

## 3. Dữ liệu (tóm tắt, chi tiết trong `notebooks/training/KET_QUA_V2.md`)

Quy luật rút ra từ các notebook đã chạy: **bộ nhỏ thì thêm dòng, bộ lớn thì thêm biến.**
- BRFSS tăng từ 683 nghìn lên 2,98 triệu dòng: ROC-AUC không đổi (0,8217 → 0,8214).
- BRFSS tăng từ 5 lên 22 biến: 0,765 → 0,835.
- NHANES tăng từ 1.680 lên 5.265 người: 0,931 → 0,947.

1. Đưa mô hình học sâu tốt nhất của notebook 09 (NHANES 2011–2016, 5.265 người) lên web, thay mô hình đang học trên 1.680 người.
2. Đưa mô hình BRFSS 22 biến lên web (cần thêm câu hỏi vào form).
3. Gộp NHANES 2021–2023 và cân nhắc 2005–2010; cần kiểm tra codebook và hỏi trước khi tải.
4. Mô hình không cần xét nghiệm (bỏ glucose và HbA1c), nhãn theo xét nghiệm, để phát hiện cả người chưa được chẩn đoán.
5. Tập test mới chưa từng xem, chỉ chạy một lần; báo cáo đường học và độ hiệu chỉnh xác suất.

## 4. Thứ tự đề xuất

| Ưu tiên | Việc | Lý do |
|---|---|---|
| 1 | A. Mở rộng KG | Đây là chỉ tiêu tối thiểu viết rõ trong bài giảng, hiện chưa đạt |
| 2 | B và C. Dự đoán và máy tính thành tool trong chat | Khớp công thức Combine của bài giảng và mũi tên trên bảng; câu 45 không còn phải nhận là "chưa làm" |
| 3 | D. Bảng 5 truy vấn × 8 mục | Bài giảng yêu cầu trực tiếp; chủ yếu là viết báo cáo |
| 4 | Dữ liệu bước 1 | Ít rủi ro, cải thiện đo được |
| sau | E–K, dữ liệu bước 2–5 | Cần thêm thời gian và bộ đánh giá mới |
