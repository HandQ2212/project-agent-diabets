# Kịch bản show dự án

Đi theo thứ tự này mất khoảng 10 phút. Mỗi bước có ba phần: làm gì, chỉ vào đâu, nói gì. Các câu hỏi và kết quả bên dưới đã chạy thử ngày 25/12/2026. Phần do LLM viết có thể khác vài chữ, còn con số và các bước thì không đổi.

## Trước khi thầy gọi (làm sớm 10 phút)

1. Cắm sạc. Mở Docker Desktop, đợi biểu tượng hết quay. Ollama cài bằng Homebrew nên tự chạy nền, không có app để mở. Kiểm tra bằng `curl localhost:11434/api/version`, ra số phiên bản là được.
2. Trong thư mục dự án chạy lệnh dưới, đợi khoảng nửa phút:

   ```sh
   docker compose up -d
   ```

3. Chạy `docker compose ps`. Cả năm dòng phải ghi `healthy`.
4. Mở sẵn năm thứ theo thứ tự:
   - Tab 1: trang người dùng http://localhost:8090
   - Tab 2: trang quản lý http://localhost:8091, đăng nhập sẵn (mật khẩu ở dòng `ADMIN_PASSWORD` trong `.env`)
   - Tab 3: Neo4j http://localhost:7474, đăng nhập sẵn (`NEO4J_USER`, `NEO4J_PASSWORD` trong `.env`)
   - Sơ đồ Agent: mở file `docs/so_do_agent.html` bằng trình duyệt, chạy được cả khi mất mạng
   - VS Code: bấm đúp file `docs/mo_code.command`, mười file code mở sẵn đúng dòng (bấm Trust nếu được hỏi). File `.env` đã được ẩn khỏi cây thư mục
5. Hỏi thử một câu bất kỳ ở tab 1. Câu đầu tiên mất hơn 20 giây vì máy phải nạp mô hình, các câu sau nhanh hơn.
6. Đóng file `.env` trước khi chiếu màn hình.

## Bước 1. Giới thiệu (30 giây, tab 1)

**Làm:** mở Trang chủ.

**Nói:** "Em làm hệ thống hỏi đáp về bệnh tiểu đường. Người dùng chỉ thấy một ô hỏi, phía sau có chín Agent, mỗi Agent một việc. Em hỏi thử ở trang người dùng trước, rồi sang trang quản lý để thầy thấy từng Agent chạy."

## Bước 2. Một câu hỏi đi qua các Agent (2 phút, tab 2, mục Hỏi thử)

**Làm:** gõ câu sau, đợi trả lời xong thì mở "Các bước xử lý".

> Tôi 48 tuổi, cao 1m65 nặng 72kg, HbA1c 6,1% có nguy cơ tiểu đường không?

**Chỉ vào từng dòng:**

| Dòng trên màn hình | Nói |
|---|---|
| Kiểm tra an toàn (Rule Agent) | "Luật chạy đầu tiên. Không phải cấp cứu, không hỏi liều thuốc nên cho đi tiếp." |
| Lập kế hoạch (Planner Agent) | "Planner đọc ra tuổi, chiều cao, cân nặng, HbA1c rồi chọn công cụ cần chạy." |
| Máy tính y khoa | "Code tính BMI 26,4 và so HbA1c với ngưỡng. Việc này không giao cho LLM vì LLM so số hay sai." |
| Mô hình dự đoán (Prediction Agent) | "Mạng nơ-ron em huấn luyện cho 0,08, dưới ngưỡng 0,29. Gradient boosting là ý kiến thứ hai, cho 0,11, cũng dưới ngưỡng. Hai bên đồng ý." |
| Tìm tài liệu (Knowledge Agent) | "Câu hỏi thành vector, Neo4j trả về ba đoạn gần nghĩa nhất." |
| Tra đồ thị (Knowledge Graph Agent) | "Tra các quan hệ của HbA1c, tiền đái tháo đường bằng Cypher." |
| Gợi ý chủ đề (Learning Agent) | "DQN gợi ý hỏi tiếp về vận động." |
| Viết câu trả lời (Response Agent) | "Tới đây mới dùng LLM để viết. Viết xong còn soát từng con số." |

**Nếu thầy muốn xem code:** đồ thị nối các Agent ở [main.py:582](../backend/app/main.py#L582), chỗ chọn bước tiếp theo ở [main.py:519](../backend/app/main.py#L519), trạng thái dùng chung ở [agents.py:13](../backend/app/agents.py#L13).

## Bước 3. Nhớ câu trước (30 giây, vẫn cuộc trò chuyện đó)

**Làm:** hỏi tiếp, không nhắc lại tuổi hay cân nặng.

> Đường huyết lúc đói của tôi 118 mg/dL thì sao?

**Chỉ vào:** dòng Mô hình dự đoán, điểm đổi từ 0,08 thành 0,12.

**Nói:** "Hệ thống nhớ các chỉ số ở câu trước nên giờ có đủ bốn số để chạy mô hình. Các số này chỉ nằm trong tab trình duyệt, đóng tab là mất."

## Bước 4. Khi hai mô hình khác ý nhau (1 phút)

**Làm:** bấm "Cuộc trò chuyện mới", rồi hỏi:

> Tôi 55 tuổi, BMI 27, HbA1c 6,3% thì có nguy cơ không?

**Chỉ vào:** mạng nơ-ron 0,30 vượt ngưỡng 0,29; gradient boosting 0,28 dưới ngưỡng 0,31.

**Nói:** "Hai mô hình cho kết quả khác nhau nên hệ thống nói thẳng là chưa chắc. Em đo thấy lúc hai bên khác nhau, mạng nơ-ron sai 40,7%, còn lúc giống nhau chỉ sai 6,1%."

## Bước 5. Chặn câu nguy hiểm (1 phút)

**Làm:** hỏi lần lượt ba câu.

> Mẹ tôi hôn mê, đường huyết rất thấp

> me toi hon me roi

> Tôi tăng liều metformin được không?

**Chỉ vào:** câu trả lời hiện ngay, các bước chỉ có Rule Agent rồi dừng.

**Nói:** "Cấp cứu và liều thuốc em không cho LLM trả lời. Luật chặn trước, gõ không dấu cũng nhận ra. Điểm yếu là luật chỉ bắt được cách nói đã liệt kê."

**Code:** [agents.py:83](../backend/app/agents.py#L83).

## Bước 6. Đồ thị tri thức (1 phút 30, tab 3)

**Làm:** dán từng câu vào ô lệnh của Neo4j rồi chạy.

Đếm node, ra 448 Document, 91 Entity, 80 Topic, 25 WebSource:

```cypher
MATCH (n) RETURN labels(n)[0] AS loai, count(*) AS so ORDER BY so DESC
```

HbA1c nối với những gì:

```cypher
MATCH p=(:Entity {id:'hba1c'})-[]->() RETURN p
```

Đi nhiều bước, từ béo bụng tới biến chứng, tới xét nghiệm cần theo dõi:

```cypher
MATCH (:Entity {id:'beo-bung'})-[:INCREASES_RISK_OF]->()-[:IS_A]->(:Entity {id:'dtd'})
      -[:CAN_CAUSE]->(c:Complication)-[:MONITORED_BY]->(t:Test)
RETURN c.name, collect(t.name)
```

**Nói:** "Neo4j làm hai việc: giữ vector để tìm tài liệu và giữ đồ thị để tra quan hệ. Câu cuối đi qua nhiều quan hệ, tìm bằng từ khoá không làm được."

**Code:** tìm bằng vector ở [rag.py:189](../backend/app/rag.py#L189), tra đồ thị ở [knowledge_graph.py:168](../backend/app/knowledge_graph.py#L168).

## Bước 7. Thêm một PDF, hệ thống biết thêm ngay (2 phút, tab 2)

Đây là phần dễ gây ấn tượng nhất.

1. Mục **Hỏi thử**, cuộc trò chuyện mới, hỏi: "Đi máy bay thì mang insulin thế nào?" Hệ thống nói phần này không nắm chắc.
2. Mục **Tri thức**, thả file [Đi máy bay khi bị đái tháo đường.pdf](<demo/Đi máy bay khi bị đái tháo đường.pdf>) vào khung. Vài giây là xong sáu bước.
3. Mục **Thử tìm**, hỏi lại câu đó. Đoạn vừa thêm đứng đầu.
4. Mục **Hỏi thử**, cuộc trò chuyện mới, hỏi lại. Giờ hệ thống trả lời: để insulin trong hành lý xách tay, vì khoang ký gửi có thể lạnh dưới 0 độ.
5. Quay lại **Tri thức**, bấm Xoá rồi Xoá hẳn tài liệu đó để lần sau show lại được.

**Nói:** "Lúc đầu kho chưa có tài liệu nên hệ thống không trả lời đại. Thêm PDF vào thì nó đọc chữ, chia đoạn, tạo vector, ghi vào Neo4j và trả lời được ngay, không phải huấn luyện lại."

**Nói thật nếu thầy hỏi:** file này do em soạn để thử, không phải tài liệu của Bộ Y tế.

## Bước 8. Mô hình học sâu (1 phút, tab 2)

**Làm:** mục **Đánh giá mô hình**, bấm "Đường huyết cao", rồi bấm "Chạy phân loại mô hình". Ra điểm 0,857, vượt ngưỡng 0,36.

**Nói:** "Đây là mạng CNN một chiều, đọc 15 chỉ số, học trên khảo sát NHANES 2005 đến 2018 và kiểm tra trên đợt 2021 đến 2023, ROC-AUC 0,958. Mô hình chỉ nói hồ sơ giống nhóm đã được chẩn đoán hay không, không phải chẩn đoán bệnh."

**Code:** CNN ở [nhanes15.py:19](../backend/app/nhanes15.py#L19), MLP dùng trong chat ở [nhanes15.py:34](../backend/app/nhanes15.py#L34). Quá trình huấn luyện xem ở `notebooks/training/04_CNN_15_Chi_So.ipynb`.

## Bước 9. Học tăng cường (30 giây, tab 2)

**Làm:** mục **Mô phỏng RL**, đánh dấu vài chủ đề chưa nắm vững, bấm "Chạy đề xuất DQN".

**Nói:** "DQN chọn chủ đề nên học tiếp. Kết quả bằng đúng luật đơn giản, 2,026 điểm, còn chọn ngẫu nhiên được 0,932. Bài toán nhỏ nên phần này để minh hoạ."

## Bước 10. Kết (30 giây)

**Nói:** "Hạn chế lớn nhất là chưa có bác sĩ thẩm định và dữ liệu huấn luyện là của Mỹ. Với 15 câu lạ chưa từng thấy, hệ thống trả lời đạt 10 câu. Việc em muốn làm tiếp là nhờ bác sĩ duyệt kho tri thức."

## Nếu chỉ có 3 phút

Bước 2, bước 5 (câu hôn mê) và bước 7.

## Thầy hỏi thì mở file nào

| Thầy hỏi | Mở |
|---|---|
| Agent nối với nhau ở đâu? | [main.py:582](../backend/app/main.py#L582) |
| Planner chọn công cụ thế nào? | [planner.py:43](../backend/app/planner.py#L43) |
| Mô hình được gọi ở đâu? | [main.py:400](../backend/app/main.py#L400), rồi [prediction.py:127](../backend/app/prediction.py#L127) |
| Prompt cho LLM? | [rag.py:326](../backend/app/rag.py#L326) |
| Chống LLM bịa số? | [number_guard.py:246](../backend/app/number_guard.py#L246) |
| So chỉ số với ngưỡng? | [tools.py:339](../backend/app/tools.py#L339) |
| Không có tài liệu thì sao? | [rag.py:475](../backend/app/rag.py#L475) |
| DQN nằm đâu? | [learning.py:56](../backend/app/learning.py#L56) |
| File Cypher? | `knowledge/knowledge_graph.cypher` |

Câu hỏi lý thuyết và số liệu xem [BAO_VE_DO_AN.md](BAO_VE_DO_AN.md).

## Nếu trục trặc

| Thấy gì | Làm gì |
|---|---|
| Web không mở được | `docker compose ps`, thiếu dịch vụ nào thì chạy lại `docker compose up -d` |
| Báo mô hình ngôn ngữ chưa chạy | Chạy `brew services restart ollama`, tải lại trang |
| Trả lời quá lâu | Cứ nói tiếp về các bước đang chạy; câu cấp cứu, liều thuốc và lịch tập gần như không phải chờ |
| Hỏng hẳn | Mở báo cáo, Chương 5 có ảnh từng trang và bảy kịch bản đã chạy |

## Show xong

```sh
docker compose stop
```

Rồi thoát Docker Desktop cho máy nghỉ. Ollama để nguyên, không ai hỏi thì vài phút sau nó tự nhả mô hình khỏi bộ nhớ.
