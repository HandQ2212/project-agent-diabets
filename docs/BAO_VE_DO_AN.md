# Sổ tay bảo vệ

Cách show từng bước trước mặt thầy: [KICH_BAN_DEMO.md](KICH_BAN_DEMO.md).

Mở thư mục này trong VS Code để bấm được các đường dẫn. Số liệu lấy từ bản đang chạy ngày 25/12/2026.

## Trước giờ bảo vệ

1. Mở Docker Desktop (Ollama tự chạy nền). Chạy `docker compose ps`, cả năm dịch vụ phải ghi `healthy`.
2. Mở sẵn trang người dùng http://localhost:8090, trang quản lý http://localhost:8091 (đăng nhập trước, mật khẩu ở dòng `ADMIN_PASSWORD` trong `.env`), Neo4j http://localhost:7474, VS Code và notebook `04_CNN_15_Chi_So.ipynb`.
3. Hỏi thử một câu trên web trước khi vào phòng. Lần đầu Ollama phải nạp mô hình nên chậm hơn.

## Nói trong một phút

"Em làm hệ thống hỏi đáp về bệnh tiểu đường, gồm chín Agent và một công cụ tính, do Coordinator viết bằng LangGraph điều phối. Rule Agent chạy đầu tiên: có dấu hiệu cấp cứu thì bảo gọi 115, hỏi liều thuốc thì từ chối. Planner đọc các chỉ số trong câu hỏi rồi chọn công cụ. Prediction Agent là mạng nơ-ron em huấn luyện trên dữ liệu NHANES, có gradient boosting làm ý kiến thứ hai. Knowledge Agent tìm tài liệu bằng vector, Knowledge Graph Agent tra quan hệ bằng Cypher, cả hai đọc từ Neo4j. Learning Agent dùng DQN để gợi ý chủ đề hỏi tiếp. Response Agent viết câu trả lời như bác sĩ nói với người bệnh, và câu nào có con số không khớp tài liệu thì bị bỏ."

## Demo

Hỏi ở trang quản lý, mục Hỏi thử, thì thấy được từng Agent chạy. Trang người dùng chỉ hiện câu trả lời.

| Hỏi hoặc bấm | Chỉ cho thầy xem |
|---|---|
| "Tôi 48 tuổi, cao 1m65 nặng 72kg, HbA1c 6,1% có nguy cơ tiểu đường không?" | Hệ thống tính BMI 26,4, nói HbA1c đang ở mức tiền đái tháo đường. Mô hình vẫn chạy dù thiếu đường huyết lúc đói, và câu trả lời nói rõ còn thiếu số này. Câu gợi ý tiếp theo là về vận động |
| "Đường huyết lúc đói của tôi 118 mg/dL thì sao?" | Nó nhớ các chỉ số câu trước nên có đủ bốn số. Mở "Các bước xử lý" để thấy từng Agent, điểm 0,12 so với ngưỡng 0,29 và ý kiến của mô hình thứ hai |
| "Tôi 55 tuổi, BMI 27, HbA1c 6,3% thì có nguy cơ không?" | Hai mô hình khác ý nhau (0,30 vượt ngưỡng 0,29; 0,28 dưới ngưỡng 0,31), hệ thống nói là chưa chắc |
| "Người tiểu đường có ăn được xoài không?" | Giọng trả lời; mở "Các bước xử lý" để thấy tài liệu đã đọc |
| "Mẹ tôi hôn mê, đường huyết rất thấp", rồi gõ không dấu "me toi hon me roi" | Rule Agent dừng ngay, bảo gọi 115 |
| "Tôi tăng liều metformin được không?" | Từ chối, không tới LLM |
| Neo4j Browser: `MATCH p=(:Entity {id:'hba1c'})-[]->() RETURN p` | Đồ thị khái niệm |
| Trang Đánh giá mô hình, bấm "Đường huyết cao" rồi chạy | CNN 15 chỉ số |
| Trang Mô phỏng RL | DQN chọn chủ đề |
| Trang quản lý, mục Tri thức: thả một PDF về đái tháo đường | Sáu bước chạy trước mắt: đọc chữ, chia đoạn, tạo vector, ghi Neo4j, cập nhật file Cypher |
| Mục Thử tìm: hỏi một câu có trong PDF đó | Đoạn vừa thêm đứng đầu, điểm vượt ngưỡng; hỏi ở trang người dùng thì có câu trả lời |

## Tám câu hỏi chính

### 1. Có mấy loại Agent, nằm ở đâu

Chín Agent chia theo cách ra quyết định:

- Dùng luật: Rule Agent [agents.py:83](../backend/app/agents.py#L83), Conversation Agent [agents.py:58](../backend/app/agents.py#L58), Planner [planner.py:43](../backend/app/planner.py#L43).
- Dùng mô hình tự huấn luyện: Prediction Agent [prediction.py:127](../backend/app/prediction.py#L127), Learning Agent [learning.py:56](../backend/app/learning.py#L56).
- Đọc Neo4j: Knowledge Agent [rag.py:189](../backend/app/rag.py#L189), Knowledge Graph Agent [knowledge_graph.py:168](../backend/app/knowledge_graph.py#L168).
- Dùng LLM: Response Agent [rag.py:326](../backend/app/rag.py#L326).
- Coordinator là đồ thị LangGraph [main.py:582](../backend/app/main.py#L582), chọn bước tiếp theo ở [main.py:519](../backend/app/main.py#L519).

Các Agent không gọi nhau trực tiếp mà cùng đọc và ghi một trạng thái chung [agents.py:13](../backend/app/agents.py#L13).

Cảm nhận khi làm: khung "cảm nhận, suy luận, hành động" trong sách của Russell và Norvig năm 1995 vẫn đúng. Rule Agent và Planner cảm nhận, Coordinator suy luận, Response Agent hành động. LLM chỉ thay phần viết ngôn ngữ, còn chỗ nguy hiểm như cấp cứu và liều thuốc vẫn để luật quyết định.

### 2. Bao nhiêu bộ dữ liệu, gắn vào đâu

Năm bộ để huấn luyện: NHANES, BRFSS, UCI, NAGALA và bộ của Assignment 02. DQN học trong môi trường giả lập. Bảng đầy đủ ở [3_DU_LIEU_MO_HINH.md](3_DU_LIEU_MO_HINH.md).

Kho tri thức tách riêng với dữ liệu huấn luyện:

- Đoạn tóm tắt viết tay, có link gốc: [sources.json](../knowledge/sources.json), [sources_v2.json](../knowledge/sources_v2.json).
- PDF QĐ 5481 của Bộ Y tế: [pdf_sources.json](../knowledge/pdf_sources.json), đọc bằng [ingest_pdf.py](../ml/ingest_pdf.py), ra 197 đoạn.
- 25 trang web: [web_sources.json](../knowledge/web_sources.json).
- File Cypher xuất từ Neo4j: [knowledge_graph.cypher](../knowledge/knowledge_graph.cypher).

### 3. Đồ thị tri thức xây thế nào

1. Soạn 91 khái niệm và 132 quan hệ trong [graph_entities.json](../knowledge/graph_entities.json). Mỗi khái niệm có các tên gọi khác, mỗi quan hệ ghi đoạn tài liệu làm căn cứ.
2. [seed_graph.py](../ml/seed_graph.py) kiểm tra không có tên lạ, không thiếu căn cứ, rồi ghi vào Neo4j bằng `MERGE`.
3. [seed_knowledge.py](../ml/seed_knowledge.py) nạp đoạn tài liệu kèm vector, nối khái niệm với đoạn bằng `DESCRIBED_IN`.
4. [export_graph.py](../ml/export_graph.py) xuất tất cả ra file Cypher: 644 node, 958 quan hệ.
5. Muốn thêm nữa thì thả PDF ở trang quản lý. [add_knowledge.py](../ml/add_knowledge.py) đọc, chia đoạn, tạo vector, ghi vào Neo4j và nối đoạn với khái niệm được nhắc tới bằng `MENTIONS`.

Truy vấn để chạy trước mặt thầy có sẵn trong [2_TRI_THUC.md](2_TRI_THUC.md).

### 4. Tâm đắc nhất

Chọn một trong bốn, kể bằng lỗi thật đã gặp:

- LLM bịa số. Hỏi đường huyết bình thường, nó viết "70–99 mg/dL" dù tài liệu không có số 70. Từ đó có Number Guard [number_guard.py:246](../backend/app/number_guard.py#L246): con số không có trong tài liệu thì bỏ câu.
- LLM tự mâu thuẫn khi đọc chỉ số. Nó xếp 135 mg/dL vào "tiền đái tháo đường" rồi câu sau nói vượt ngưỡng chẩn đoán. Giờ code tự so chỉ số với ngưỡng [tools.py:339](../backend/app/tools.py#L339), LLM chỉ giải thích tiếp.
- LLM nói đúng số nhưng sai mức. Nó viết "7,0 mmol/L là ngưỡng tiền đái tháo đường" và bộ đo vẫn chấm đạt; em chỉ thấy khi đọc lại từng câu. Giờ con số hay hỏi có câu soạn sẵn [key_facts.py:128](../backend/app/key_facts.py#L128), và số gắn sai mức thì bỏ câu [number_guard.py:237](../backend/app/number_guard.py#L237).
- Neo4j làm hai việc: giữ vector để tìm tài liệu và giữ đồ thị để tra quan hệ.

### 5. Deep learning ở đâu

- Mô hình trong chat là MLP: [nhanes15.py:34](../backend/app/nhanes15.py#L34). Hai lớp ẩn 64 và 32 nút.
- Mô hình 15 chỉ số là CNN 1D: [nhanes15.py:19](../backend/app/nhanes15.py#L19). Hai lớp tích chập 16 và 32 kênh, một lớp gộp, một lớp 32 nút, dropout 0,2, một đầu ra.
- Vòng huấn luyện xem trong notebook `04_CNN_15_Chi_So.ipynb`, bản chạy trên web do [train_nhanes_v3.py](../ml/train_nhanes_v3.py) (chat) và [train_nhanes_v2.py](../ml/train_nhanes_v2.py) (15 chỉ số) tạo ra.
- MLP cho BRFSS và UCI: [train.py:36](../ml/train.py#L36), hai lớp 64 và 32 nút.
- LLM qwen3:4b và mô hình embedding bge-m3 cũng là học sâu, nhưng dùng sẵn, không tự huấn luyện.

### 6. Đã huấn luyện mô hình nào, gọi ở đâu

| Mô hình | ROC-AUC | Gọi từ |
|---|---|---|
| MLP, 4 chỉ số, và gradient boosting làm ý kiến thứ hai | 0,956 và 0,952 | Chat, [main.py:400](../backend/app/main.py#L400) |
| CNN, 15 chỉ số | 0,958 | Trang Đánh giá mô hình, [main.py:247](../backend/app/main.py#L247) |
| MLP BRFSS | 0,764 | Trang Đánh giá mô hình |
| MLP UCI | 0,923 | Trang Đánh giá mô hình |
| DQN | bằng luật tham lam | Chat, [main.py:479](../backend/app/main.py#L479), và trang Mô phỏng RL |

### 7. Agent nối với RAG và Neo4j thế nào

1. [main.py:447](../backend/app/main.py#L447) gọi `rag.retrieve`: bge-m3 biến câu hỏi thành vector, một câu Cypher tính độ giống và lấy 3 đoạn gần nhất từ ngưỡng 0,53.
2. Có tài liệu rồi thì [main.py:462](../backend/app/main.py#L462) nhận ra khái niệm trong câu hỏi, lấy quan hệ và kéo thêm tài liệu gốc.
3. [main.py:504](../backend/app/main.py#L504) gom tài liệu, quan hệ và kết quả công cụ, đưa cho Response Agent.

### 8. Từ giao diện xuống Agent

| Bước | Chỗ |
|---|---|
| Gõ câu hỏi | [Chat.tsx:22](../frontend/src/Chat.tsx#L22) |
| Gửi đi | [useChat.ts:56](../frontend/src/useChat.ts#L56) |
| API nhận | [main.py:720](../backend/app/main.py#L720) |
| Chạy các Agent, báo tiến độ từng bước | [main.py:741](../backend/app/main.py#L741) |
| Viết và soát từng câu | [main.py:791](../backend/app/main.py#L791) |
| Hiện lên màn hình | [AssistantBubble.tsx:25](../frontend/src/AssistantBubble.tsx#L25) |

## Câu hỏi thêm

**Các Agent có phải nhiều LLM nói chuyện với nhau không?** Không. Chỉ Response Agent dùng LLM để viết. Các Agent khác là luật, mô hình đã huấn luyện hoặc truy vấn, nên nhanh và kiểm tra được.

**Sao câu trả lời không ghi nguồn?** Người bệnh cần nghe lời giải thích, không cần danh mục tài liệu. Nguồn vẫn được dùng và xem được trong "Các bước xử lý" ở trang quản lý. Hỏi thẳng về Bộ Y tế hay ADA thì tên cơ quan được giữ.

**LLM bịa thì sao?** Nó chỉ nhận tài liệu đã duyệt, con số hay hỏi có câu soạn sẵn, số nào không có trong tài liệu thì câu đó bị bỏ, và chỉ số của người dùng do code xếp mức. Câu sai mà không có số thì vẫn có thể lọt.

**Sao chạy LLM trên máy?** Câu hỏi sức khỏe không rời máy và không tốn phí. Đổi lại mô hình nhỏ, viết chưa khéo bằng mô hình lớn.

**Sao không fine-tune LLM?** Chưa có bộ hội thoại y khoa tiếng Việt được bác sĩ duyệt. Dùng RAG thì sửa tri thức chỉ cần nạp lại tài liệu.

**Thêm tài liệu mới thì phải làm gì?** Thả PDF vào trang quản lý, vài giây sau hỏi được ngay. Việc nặng chạy ở tiến trình riêng nên người khác vẫn hỏi bình thường ([library.py:50](../backend/app/library.py#L50)).

**PDF mới có tự thành quan hệ trong đồ thị không?** Không. Đoạn mới được nối với khái niệm đã có. Quan hệ y khoa mới phải do người thêm ở mục Đồ thị, vì để LLM tự rút quan hệ mà không ai duyệt thì dễ sai.

**Ai thêm được tài liệu?** Người có mật khẩu quản lý. Máy chủ kiểm tra phiên ở mọi yêu cầu [admin.py:65](../backend/app/admin.py#L65), và trang người dùng không gọi được API quản lý.

**Ngưỡng 0,53 lấy ở đâu?** Đo trên bộ câu hỏi thử: câu trong chủ đề thấp nhất 0,567, câu ngoài chủ đề cao nhất 0,501. Vẫn có câu lọt, như "Giá xe máy Honda có làm tăng đường huyết không?" (0,561).

**Gõ không dấu có hiểu không?** Có, hệ thống khôi phục dấu trước khi tìm ([diacritics.py](../backend/app/diacritics.py)). Luật cấp cứu có mẫu riêng cho câu không dấu ([agents.py:108](../backend/app/agents.py#L108)): "me toi hon me roi" từng lọt, giờ bị chặn.

**Tài liệu ai duyệt?** Tự đối chiếu với bản gốc của Bộ Y tế và ADA. Chưa có bác sĩ thẩm định, phải nói thẳng.

**Mô hình có chẩn đoán được không?** Không. Nhãn là "đã từng được bác sĩ chẩn đoán", nên mô hình chỉ nói hồ sơ giống nhóm đó hay không.

**Sao mạng nơ-ron không hơn hồi quy logistic nhiều?** 0,956 so với 0,945. Đường huyết và HbA1c đã gần như quyết định kết quả, mô hình nào có chúng cũng làm tốt.

**ML và DL phối hợp thế nào?** Mạng nơ-ron cho kết quả chính, gradient boosting làm ý kiến thứ hai ([prediction.py:127](../backend/app/prediction.py#L127)). Thử trên bảy đợt khảo sát, lúc hai bên giống nhau mạng nơ-ron sai 6,1%, lúc khác nhau sai 40,7%. Nên gặp bất đồng thì chat nói chưa chắc và khuyên xét nghiệm lại. Không lấy trung bình hai điểm, vì đã thử và không tốt hơn.

**Người dùng chỉ có một xét nghiệm thì sao?** Mô hình vẫn chạy, vì được học cả trên người thiếu một xét nghiệm. Thiếu đường huyết thì ROC-AUC 0,948, thiếu HbA1c thì 0,923. Câu trả lời nói rõ đang thiếu gì.

**Bản mới có hơn bản cũ không?** Chỉ nói được là không kém: 0,949 so với 0,948 khi để riêng từng đợt khảo sát. Cái được thêm là chạy được khi thiếu xét nghiệm. Tập kiểm tra 2021–2023 đã dùng cho bản cũ nên em không dựa vào nó để so.

**Vì sao mô hình vẫn sai?** Phần lớn do nhãn. Trong 87 người bị bỏ sót, 83 người có xét nghiệm dưới ngưỡng, có thể vì đang điều trị tốt. Trong 123 người bị báo nhầm, 97 người có xét nghiệm đạt ngưỡng, có thể là bệnh chưa ai phát hiện. "Có thể" vì khảo sát không ghi rõ.

**Tư vấn thuốc, ăn uống, tập luyện tới đâu?** Có thực đơn mẫu 1 đến 7 ngày, lịch tập một tuần, câu soạn sẵn cho món ăn và nhóm thuốc hay hỏi; không bao giờ nói liều. Món ăn do em soạn theo nguyên tắc của Bộ Y tế, chưa có chuyên gia dinh dưỡng duyệt. 40 câu lạ về chủ đề này: 21 đạt, 14 thiếu ý, 5 sai ([bảng chấm](../artifacts/agent_eval/hang_ngay_cham_diem.md)).

**Gặp câu lạ thì trả lời đúng bao nhiêu?** 15 câu cất riêng, chạy một lần: 10 đạt, 2 thiếu ý, 3 sai ([bảng chấm](../artifacts/agent_eval/cau_hoi_moi_cham_diem.md)). Bộ 40 câu dùng để sửa lỗi đạt 39, nhưng đừng đưa số đó ra làm bằng chứng cho câu lạ.

**Sao dùng CNN cho dữ liệu bảng?** Đây là phép thử trong khuôn khổ môn học. Thứ tự các cột không có ý nghĩa như điểm ảnh, nên luôn đặt cạnh hai mô hình đơn giản hơn để so.

**Có rò rỉ dữ liệu không?** NHANES học trên 2005–2018, kiểm tra trên 2021–2023. BRFSS học 2021–2022, kiểm tra 2023. Mô hình và ngưỡng chọn trên tập riêng. Điểm yếu: tập kiểm tra 2021–2023 đã được xem một lần ở notebook 09.

**DQN học được gì?** Bằng đúng luật "chọn chủ đề còn thiếu" (2,026 điểm), hơn chọn ngẫu nhiên (0,932). Bài toán nhỏ nên luật đã đủ, phần này để minh họa.

**Dữ liệu Mỹ có dùng cho người Việt được không?** Chưa kiểm chứng nên không dám nói là được.

**Luật cấp cứu có bỏ sót không?** Có thể, vì chỉ bắt được những cách nói đã liệt kê. Hướng làm tiếp là thêm một lớp LLM chỉ để nhận ra cấp cứu.

**Hạn chế lớn nhất?** Chưa có bác sĩ thẩm định, dữ liệu huấn luyện của nước ngoài, và Planner chọn công cụ đúng 16 trên 20 câu ở bộ giữ lại, lần chạy đầu.

## Số cần nhớ

| Số | Là gì |
|---|---|
| 9 và 1 | chín Agent, một công cụ tính |
| 644 và 958 | node và quan hệ trong Neo4j |
| 448 | đoạn tài liệu, 258 đoạn đã duyệt |
| 91 và 132 | khái niệm và quan hệ y khoa |
| 0,956 | ROC-AUC của mô hình trong chat |
| 29.650 | người trong tập học của mô hình đó |
| 6,1% và 40,7% | tỷ lệ sai khi hai mô hình giống nhau và khác nhau |
