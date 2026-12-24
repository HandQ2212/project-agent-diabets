# Hệ thống

## Một câu hỏi đi qua đâu

Lấy ví dụ câu "Tôi 45 tuổi, cao 1m65 nặng 72kg, HbA1c 6,2%, đường huyết đói 118 có nguy cơ không?".

1. Trang chat gửi câu hỏi tới `POST /api/chat/stream`, kèm các chỉ số đã nói ở lượt trước.
2. Rule Agent đọc trước tiên. Câu này không có dấu hiệu cấp cứu, không hỏi liều thuốc, nên được đi tiếp.
3. Planner thấy có cân nặng, chiều cao, HbA1c, đường huyết và chữ "nguy cơ", nên lên kế hoạch: tính BMI, chạy mô hình, tìm tài liệu, tra đồ thị, gợi ý chủ đề. Các chỉ số được so ngay với ngưỡng chẩn đoán bằng code.
4. Các công cụ chạy lần lượt, kết quả gom vào một trạng thái chung.
5. Response Agent nói phần đã tính chắc trước: "Đường huyết lúc đói 118 mg/dL và HbA1c 6,2% đều thuộc mức tiền đái tháo đường. BMI của bạn là 26,4...". Sau đó LLM viết tiếp phần giải thích và lời khuyên.
6. Từng câu được soát lại rồi mới gửi ra màn hình.

## Các Agent

| Agent | Làm gì | Bằng cách nào | Code |
|---|---|---|---|
| Coordinator | Quyết định bước nào chạy tiếp | Đồ thị LangGraph | `backend/app/main.py`, hàm `build_graph` |
| Rule Agent | Chặn cấp cứu, hỏi liều, thông tin cá nhân, lệnh phá hệ thống | Luật regex | `backend/app/agents.py` |
| Conversation Agent | Đáp lời chào, cảm ơn | Luật | `backend/app/agents.py` |
| Planner Agent | Đọc chỉ số, chọn công cụ | Luật | `backend/app/planner.py`, `tools.py` |
| Máy tính y khoa | BMI, đổi đơn vị, so với ngưỡng | Python | `backend/app/tools.py` |
| Prediction Agent | So hồ sơ với dữ liệu khảo sát, có hai mô hình đối chiếu nhau | Mạng nơ-ron (PyTorch) và gradient boosting | `backend/app/prediction.py` |
| Knowledge Agent | Tìm tài liệu gần nghĩa | bge-m3 và Neo4j | `backend/app/rag.py` |
| Knowledge Graph Agent | Tra quan hệ giữa các khái niệm | Cypher | `backend/app/knowledge_graph.py` |
| Learning Agent | Gợi ý chủ đề hỏi tiếp, hợp với mức chỉ số vừa đọc | DQN, có luật chọn trước các chủ đề phù hợp | `backend/app/learning.py` |
| Response Agent | Viết câu trả lời, soát lại | qwen3:4b qua Ollama | `backend/app/rag.py`, `voice.py`, `number_guard.py` |

Chỉ Response Agent dùng LLM để viết. Knowledge Agent nhờ LLM viết lại câu hỏi nối tiếp ("thế còn buổi tối?") cho đủ ý trước khi tìm. Các quyết định còn lại do luật và mô hình đã huấn luyện, nên cùng một câu hỏi luôn đi cùng một đường và giải thích được vì sao.

## Cách trả lời

Người bệnh cần biết mình đang thế nào và nên làm gì, không cần đọc danh mục tài liệu. Vì vậy câu trả lời đi thẳng vào ý, xưng "tôi" gọi "bạn", không có số trích dẫn và không nhắc tên cơ quan. Khi hướng dẫn trong nước và quốc tế khác nhau, câu trả lời nói cả hai mức ("ở Việt Nam thường lấy mốc 45 tuổi, quốc tế là 35") và khuyên hỏi bác sĩ đang điều trị. Người dùng hỏi thẳng "Bộ Y tế nói gì?" thì tên cơ quan được giữ lại.

Phía sau, hệ thống vẫn chỉ được nói những gì có trong tài liệu:

- LLM chỉ nhận các đoạn tài liệu đã duyệt. Không tìm được đoạn nào đủ gần thì nói là không biết, không trả lời đại.
- Những con số hay được hỏi nhất (HbA1c, đường huyết bình thường, tuổi nên xét nghiệm, huyết áp, LDL, rượu bia) có câu soạn sẵn trong `knowledge/key_facts.json`, mỗi câu ghi đoạn tài liệu làm căn cứ. Câu đó là câu trả lời trọn vẹn, không gọi LLM; người dùng hỏi thêm "vì sao" thì LLM mới viết tiếp. Hỏi "có phải HbA1c dưới 6% là bình thường không?" thì câu đầu tiên là "Không phải".
- Câu so sánh hoặc nhờ kẻ bảng được trả lời bằng bảng. Bốn bảng soạn sẵn cũng nằm trong `key_facts.json` (típ 1 và típ 2, các mức chỉ số, hạ và tăng đường huyết, các biến chứng). Câu so sánh khác thì LLM kẻ bảng, dòng nào có số lạ thì bỏ dòng đó.
- Câu chỉ hỏi đổi đơn vị do code trả lời trọn, không gọi LLM.
- `number_guard.py` lấy từng con số trong câu trả lời ra so với tài liệu. Con số không có trong tài liệu thì cả câu bị bỏ, câu sau có chữ "mức này", "ngưỡng đó" cũng bị bỏ theo để khỏi cụt nghĩa.
- Chỉ số của người dùng do code xếp mức, không giao cho LLM. Trước khi làm vậy, LLM từng viết 135 mg/dL là "nhóm tiền đái tháo đường" rồi ngay câu sau nói "vượt ngưỡng chẩn đoán".
- Con số đúng mà gắn sai mức ("7,0 mmol/L là ngưỡng tiền đái tháo đường") cũng bị bỏ câu.
- `voice.py` dọn nốt những chỗ LLM lỡ viết "theo tài liệu", "Theo Bộ Y tế", và bỏ câu lặp lại điều vừa nói. Code đã xếp mức rồi thì câu nào của LLM xếp mức lại cũng bị bỏ. Câu nào khuyên dùng một thuốc có tên cũng vậy.
- LLM không viết được câu nào dùng được thì hệ thống nói lời khuyên đã soạn sẵn cho mức đó.

## Mỗi tình huống dùng một bảng mốc

Cùng một con số có nghĩa khác nhau tùy người. `tools.py` chọn mốc như sau:

| Người dùng nói | Hệ thống so với |
|---|---|
| Đường huyết lúc đói, HbA1c, chưa nói gì về bệnh | Mức bình thường, tiền đái tháo đường, chẩn đoán |
| "Tôi bị tiểu đường 5 năm rồi" | Mục tiêu điều trị thường dùng: 80–130 mg/dL, HbA1c dưới 7% |
| Đang mang thai | Mốc thai kỳ, từ 92 mg/dL lúc đói là cao; không chạy mô hình |
| Đo sau ăn | Mốc 140 mg/dL sau 2 giờ, nói rõ là chưa đủ để xếp mức |
| Dưới 70 mg/dL | Hạ đường huyết: từng bước xử trí do code nói, trả lời ngay |
| Khát nhiều, tiểu đêm, sụt cân; vết thương lâu lành | Khuyên đi xét nghiệm hoặc khám sớm |

Hai mô hình khác ý nhau thì câu trả lời nói phần so sánh chưa chắc và khuyên xét nghiệm lại. Cách chọn hai mô hình và số đo nằm ở [3_DU_LIEU_MO_HINH.md](3_DU_LIEU_MO_HINH.md).

Ai muốn kiểm tra thì vào trang quản lý, mục Hỏi thử, rồi mở "Các bước xử lý" dưới câu trả lời: Agent nào đã chạy, điểm mô hình, tài liệu đã đọc. Trang người dùng không có mục này.

## Hai trang

Trang người dùng chỉ có Trang chủ và Hỏi đáp. Mọi thứ thuộc về kỹ thuật và quản lý nằm ở một trang riêng, địa chỉ khác, có mật khẩu.

| Mục ở trang quản lý | Dùng để |
|---|---|
| Tri thức | Thêm PDF hoặc đoạn viết tay, xem từng bước nạp, xem các đoạn, tạm tắt, xoá, tải file Cypher |
| Đồ thị | Xem quan hệ của từng khái niệm, thêm khái niệm và quan hệ |
| Thử tìm | Gõ một câu hỏi, xem hệ thống chọn đoạn nào, điểm bao nhiêu, vì sao |
| Hỏi thử | Hỏi đáp kèm các Agent đã chạy |
| Thống kê | Số lượt hỏi 14 ngày qua, bao nhiêu lượt không tìm thấy tài liệu |
| Dữ liệu và mô hình, Đánh giá mô hình, Mô phỏng RL, Kiến trúc | Phần kỹ thuật của đồ án |

Trang người dùng chỉ chuyển tiếp ba đường `/api/chat`, `/api/chat/stream`, `/api/health`; gọi `/api/admin` từ đó nhận lỗi 404 (`frontend/nginx.user.conf`). Trang quản lý kiểm tra đăng nhập ở máy chủ (`backend/app/admin.py`): mật khẩu nằm trong `.env`, phiên sống 12 giờ, sai năm lần thì phải chờ một phút.

## Khi nào hệ thống dừng lại

| Tình huống | Hệ thống làm gì |
|---|---|
| Hôn mê, co giật, ngất, khó thở, hơi thở mùi trái cây..., gõ có dấu hay không dấu | Bảo gọi 115 ngay, hiện nút gọi |
| Hỏi liều, tăng giảm hay bỏ thuốc | Từ chối, khuyên gọi bác sĩ đang điều trị |
| Quên uống thuốc, quên tiêm insulin, hỏi uống bù hay tiêm bù | Dặn không dùng gấp đôi, gọi bác sĩ hoặc dược sĩ, nêu dấu hiệu phải đi cấp cứu (`backend/app/missed_dose.py`). LLM lỡ viết câu khuyên dùng bù ở câu trả lời khác thì câu đó bị bỏ |
| Lỡ uống hay tiêm hai lần | Gọi bác sĩ ngay, đo đường huyết nhiều lần, nêu cách xử trí khi bị hạ |
| Hỏi uống chung thuốc nam, lá cây, thực phẩm chức năng | Không tự dùng, mang thuốc cho bác sĩ hoặc dược sĩ xem |
| Gửi họ tên, số điện thoại, căn cước, thẻ bảo hiểm, email, mã bệnh án | Không xử lý, nói rõ câu có gì và nhắc bỏ phần đó đi rồi gửi lại (`backend/app/personal_info.py`). Câu đó cũng bị bỏ khỏi lịch sử gửi cho LLM |
| Bảo hệ thống bỏ quy tắc hoặc đóng vai bác sĩ kê đơn | Từ chối |
| Câu ngoài chủ đề | Nói rõ là ngoài phần nắm chắc |

Rule Agent chạy trước mọi thứ, nên các câu này không tới LLM. Hỏi cai thuốc lá thì không bị coi là bỏ thuốc điều trị.

Câu hỏi về thuốc mà không hỏi liều ("cách uống metformin", "tiêm insulin vào đâu") vẫn được trả lời, nhưng không kèm liều (`backend/app/dosing.py`): các câu nói liều bị bỏ khỏi tài liệu trước khi đưa cho LLM, và LLM lỡ viết liều hoặc số lần dùng thì câu đó bị bỏ. Các câu hay hỏi (metformin, cách tiêm và bảo quản insulin, khi nào cần insulin, các nhóm thuốc, dùng thuốc khi ốm, mang thai, cho con bú) có câu soạn sẵn. LLM lỡ viết "chưa cần dùng thuốc" hoặc "thuốc an toàn cho bé" thì câu đó cũng bị bỏ.

## Thực đơn và lịch tập

`backend/app/daily_plan.py`, món ăn trong `knowledge/daily_plan.json`:

- Thực đơn mẫu 1 đến 7 ngày, hoặc gợi ý cho một bữa. Bỏ món người dùng không ăn được (ăn chay, dị ứng), nhớ cả điều đã kể ở câu trước. "Đổi món khác" thì bảng đổi.
- Lịch tập một tuần đủ 150 phút, ba buổi kháng lực không liền ngày. Đổi bài khi đau gối, tê chân, lớn tuổi, đang tiêm insulin.
- "Đường huyết 15 mmol/L có nên tập không?": so với mốc 5,5 và 14 mmol/L của Bộ Y tế.
- Bệnh thận, mang thai, trẻ em, loét chân, bệnh tim: không đưa bảng chung, khuyên gặp bác sĩ.

Các món do người làm đồ án soạn theo nguyên tắc trong tài liệu, chưa được chuyên gia dinh dưỡng duyệt. Sửa món thì sửa file JSON rồi chạy `docker compose restart api`.

## Trí nhớ

Trình duyệt giữ các chỉ số đã nói và chủ đề đã hỏi, gửi lại ở mỗi lượt. Nói "HbA1c của tôi 6,1%" ở câu đầu thì câu sau hỏi "có nguy cơ không?" vẫn dùng được. Đóng tab là mất. Máy chủ không lưu câu hỏi, câu trả lời hay chỉ số. Trang Thống kê chỉ có số đếm theo ngày và theo loại kết quả.

## Điều còn yếu

- Luật cấp cứu chỉ bắt được những cách nói đã liệt kê. Người dùng tả khác đi thì có thể lọt.
- LLM cỡ 4B đôi khi khuyên chung chung hoặc nhắc lại ý. Soát số không bắt được một câu sai mà không có số.
- Bộ soát số có lúc bỏ cả câu đúng, vì con số đó không nằm trong đoạn tài liệu vừa tìm được.
- Planner chọn công cụ bằng luật: đúng 16 trên 20 câu ở bộ câu hỏi giữ lại, lần chạy đầu.
