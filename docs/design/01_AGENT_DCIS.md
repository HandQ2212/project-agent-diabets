Mình đề xuất xây dựng một hệ thống **Diabetes Clinical Intelligence System (DCIS)** — một hệ thống AI chuyên sâu về bệnh Đái tháo đường, có khả năng tiếp nhận thông tin, suy luận lâm sàng, đặt câu hỏi, phân tích tình trạng và đưa ra hướng xử lý theo cách tư duy của bác sĩ chuyên khoa Nội tiết.

Điểm khác biệt là hệ thống không đơn thuần lấy kiến thức từ tài liệu rồi trả lời, mà phải có khả năng **tư duy dựa trên ngữ cảnh, giả thuyết, dữ liệu bệnh nhân và các quy tắc y khoa**.

Bạn có thể thiết kế nó để giao tiếp tự nhiên như bác sĩ, không cần hiển thị trích dẫn hoặc tài liệu tham khảo trong mỗi câu trả lời. Tuy nhiên, hệ thống vẫn phải dựa trên kiến thức y khoa được kiểm chứng ở bên trong và không tự nhận mình là bác sĩ thật.

# **1. Hệ thống cần có những năng lực gì?**

**Tư duy lâm sàng (Clinical Reasoning)**

Không chỉ tìm câu trả lời có sẵn. AI cần liên kết triệu chứng, bệnh sử, thuốc, xét nghiệm và các yếu tố nguy cơ để đưa ra những khả năng cần xem xét, biết khi nào chưa đủ dữ liệu để kết luận.

**Khai thác bệnh sử (Clinical Interview)**

Biết hỏi thêm những câu thật sự quan trọng, thay vì yêu cầu người dùng điền một biểu mẫu dài ngay từ đầu.

**Trí nhớ bệnh nhân (Patient Memory)**

Ghi nhớ có sự đồng ý các thông tin như loại đái tháo đường, thuốc đang sử dụng, HbA1c, đường huyết và lịch sử sức khỏe, đồng thời phân biệt dữ liệu đã xác minh với lời kể của người dùng.

**Phân tích và theo dõi (Longitudinal Analysis)**

Nhận ra xu hướng đường huyết theo ngày, tuần, tháng; phát hiện những thay đổi đáng chú ý thay vì đánh giá từng chỉ số độc lập.

**Đánh giá nguy cơ và tự kiểm tra**

Phân biệt câu hỏi thông thường với dấu hiệu cần cấp cứu, kiểm tra tính nhất quán của kết luận và không đưa ra quyết định điều trị nguy hiểm khi thiếu thông tin.

# **2. Kiến trúc tổng thể đề xuất**

Mình khuyên dùng kiến trúc **Hybrid Multi-Agent + Clinical Reasoning Engine + Medical Rules + Long-Term Memory**.

Nghĩa là phối hợp khả năng suy luận linh hoạt của LLM với các thành phần xử lý dữ liệu và luật y khoa có thể kiểm thử độc lập, thay vì để mọi quyết định phụ thuộc hoàn toàn vào LLM.

KIẾN TRÚC LOGIC

**Bệnh nhân / Người dùng**

Câu hỏi, triệu chứng, xét nghiệm, lịch sử sức khỏe

**Input & Clinical Safety Gate**

Xác định phạm vi Đái tháo đường, chuẩn hóa dữ liệu, kiểm tra tình huống khẩn cấp

**Clinical Orchestrator**

Điều phối suy luận, chọn chuyên môn cần thiết, xác định thông tin còn thiếu

Diagnosis Agent

Đánh giá chẩn đoán

Treatment Agent

Kiến thức điều trị

Lifestyle Agent

Dinh dưỡng, vận động

Complication Agent

Nguy cơ và biến chứng

Clinical Memory

Knowledge Base

Rule Engine

**Clinical Verifier + Response Composer**

Kiểm tra an toàn, sự phù hợp với bệnh nhân và tạo câu trả lời tự nhiên

**Phản hồi cho người dùng**

Giải thích, hỏi thêm, khuyến nghị bước tiếp theo hoặc chuyển cấp cứu

Lưu ý: các agent trên là những **vai trò logic**, không nhất thiết phải gọi 4–8 mô hình AI cho mọi câu hỏi. Orchestrator chỉ kích hoạt những thành phần thực sự cần thiết. Những tình huống nguy hiểm phải được xử lý ngay qua Safety Gate, không chờ toàn bộ hệ thống suy luận xong.

# **3. Thiết kế các AI Agent chuyên môn**

Mình đề xuất 7 agent chính, trong đó 4 agent trực tiếp đảm nhiệm các nhóm kiến thức về Đái tháo đường.

| Agent                        | Nhiệm vụ           | Cách hoạt động                                                                    |
| ---------------------------- | ------------------ | --------------------------------------------------------------------------------- |
| **1. Clinical Orchestrator** | Bộ não điều phối   | Xác định mục tiêu, chọn agent, tổng hợp kết quả                                   |
| **2. Clinical Interview**    | Khai thác bệnh sử  | Hỏi những thông tin quan trọng còn thiếu                                          |
| **3. Diagnosis Agent**       | Đánh giá chẩn đoán | Phân tích triệu chứng, chỉ số, khả năng mắc bệnh và các điểm chưa chắc chắn       |
| **4. Treatment Agent**       | Kiến thức điều trị | Giải thích thuốc, cơ chế, nguy cơ, tương tác và lưu ý điều trị                    |
| **5. Lifestyle Agent**       | Lối sống           | Dinh dưỡng, vận động, giấc ngủ, kiểm soát cân nặng                                |
| **6. Complication Agent**    | Biến chứng         | Phân tích những dấu hiệu liên quan đến thận, mắt, thần kinh, tim mạch và bàn chân |
| **7. Clinical Verifier**     | Kiểm định          | Phát hiện kết luận thiếu căn cứ, mâu thuẫn hoặc khuyến nghị nguy hiểm             |

Bên cạnh các agent này là hai thành phần độc lập rất quan trọng:

- **Triage Engine:** Đánh giá mức độ khẩn cấp bằng các quy tắc y khoa đã kiểm thử, kết hợp AI để hiểu ngôn ngữ tự nhiên.
- **Medical Knowledge Engine:** Cung cấp kiến thức chuyên môn cho các agent, có quản lý phiên bản và người thẩm định.

Với thai kỳ, trẻ em, người cao tuổi, đái tháo đường type 1 hoặc những bệnh nhân có bệnh thận, hệ thống cần có các nhánh chuyên môn riêng. Không nên sử dụng một bộ quy tắc giống nhau cho tất cả.

# **4. Xây dựng khả năng suy luận giống bác sĩ**

Đây là phần tạo nên giá trị thực sự của hệ thống.

Một chatbot bình thường nhận câu hỏi rồi sinh câu trả lời. Hệ thống của bạn nên sử dụng một **Clinical Reasoning Loop**:

1. **Nhận diện vấn đề:** Người dùng đang hỏi về chẩn đoán, theo dõi đường huyết, thuốc hay biến chứng?
2. **Đọc ngữ cảnh bệnh nhân:** Người này đã mắc bệnh chưa, loại nào, đang dùng thuốc gì, có bệnh đi kèm không?
3. **Đánh giá dữ liệu:** Triệu chứng và xét nghiệm nào đã có, dữ liệu nào thiếu hoặc không đáng tin cậy?
4. **Xây dựng giả thuyết:** Có những khả năng giải thích nào cần xem xét? Khả năng nào cần ưu tiên loại trừ vì nguy hiểm?
5. **Chọn hành động:** Trả lời ngay, hỏi thêm, đề xuất trao đổi với bác sĩ về xét nghiệm, hay hướng dẫn tìm chăm sóc khẩn cấp?
6. **Kiểm chứng:** Câu trả lời có phù hợp với thông tin bệnh nhân, kiến thức y khoa và các giới hạn an toàn không?
7. **Phản hồi và cập nhật:** Giao tiếp tự nhiên, ghi nhận dữ liệu mới nếu người dùng đồng ý.

## **Ví dụ cách AI xử lý**

Người dùng hỏi:

> Đường huyết của tôi là 240, có nguy hiểm không?

**Chatbot thông thường** có thể giải thích một mức đường huyết cao rồi đưa ra lời khuyên chung.

**Hệ thống DCIS** sẽ nhận ra rằng chưa đủ thông tin để đánh giá chính xác.

Xử lý bên trongPhản hồi người dùng

**Clinical Orchestrator**

Đang đánh giá

| Vấn đề           | Đánh giá đường huyết                                      |
| ---------------- | --------------------------------------------------------- |
| Thông tin có sẵn | Giá trị 240, chưa có đơn vị                               |
| Thông tin thiếu  | Đơn vị đo, thời điểm đo, triệu chứng, loại đái tháo đường |
| Ưu tiên          | Sàng lọc dấu hiệu cấp cứu trước                           |
| Hành động        | Hỏi thêm có chọn lọc, không kết luận vội                  |

Điều quan trọng là AI **không hỏi tất cả thông tin có thể hỏi**. Nó cần xác định câu hỏi nào làm thay đổi đáng kể quyết định tiếp theo.

# **5. Xây dựng Medical Memory — trí nhớ của bác sĩ**

Để tránh việc mỗi cuộc hội thoại đều bắt đầu từ con số 0, hệ thống cần quản lý hồ sơ bệnh nhân.

Mình đề xuất chia trí nhớ thành ba tầng.

| Tầng                      | Dữ liệu                                                                         |
| ------------------------- | ------------------------------------------------------------------------------- |
| Working Memory            | Câu hỏi hiện tại, thông tin vừa cung cấp, vấn đề đang đánh giá                  |
| Patient Long-Term Memory  | Tiền sử, thuốc, xét nghiệm, các lần đo đường huyết, diễn biến theo thời gian    |
| Clinical Knowledge Memory | Kiến thức đái tháo đường, quy trình đánh giá, chống chỉ định và quy tắc an toàn |

Một điểm rất quan trọng: **không được biến suy đoán của AI thành dữ kiện y tế đã xác nhận**.

Ví dụ, nếu AI cho rằng bệnh nhân có khả năng mắc đái tháo đường type 2, hồ sơ phải ghi nhận đó là một *giả thuyết*, chứ không phải chẩn đoán.

Dữ liệu y tế nên có thêm nguồn gốc, thời gian ghi nhận, đơn vị đo, mức độ xác minh và trạng thái đồng ý lưu trữ.

## **Dữ liệu nên hỗ trợ**

- **Hồ sơ nền:** Tuổi, tiền sử bệnh, loại đái tháo đường đã được xác nhận, thai kỳ nếu có liên quan.
- **Xét nghiệm:** HbA1c, glucose lúc đói, OGTT, chức năng thận, albumin niệu và những kết quả có liên quan.
- **Dữ liệu liên tục:** Đường huyết từ máy đo hoặc CGM, bao gồm thời gian và xu hướng.
- **Điều trị:** Thuốc đang sử dụng, thuốc được bác sĩ kê, các phản ứng bất lợi đã ghi nhận.
- **Hành vi:** Bữa ăn, vận động, giấc ngủ và những thay đổi lối sống mà người dùng chọn theo dõi.

Có thể hỗ trợ nhập thủ công, file xét nghiệm hoặc dữ liệu từ thiết bị sức khỏe. Tuy nhiên cần phân biệt dữ liệu từ cảm biến với kết quả xét nghiệm phòng thí nghiệm.

# **6. Medical Knowledge Engine — kho kiến thức chuyên khoa**

Mình không khuyên cho AI truy cập Internet rồi tự tổng hợp kiến thức y khoa trong lúc đang trả lời người bệnh.

Thay vào đó, nên xây dựng một kho kiến thức có kiểm soát, dùng các hướng dẫn chuyên môn hiện hành, được bác sĩ thẩm định. Chẳng hạn, bộ ADA Standards of Care 2026 có các nhóm chuyên môn từ chẩn đoán, điều trị, công nghệ đến thai kỳ và biến chứng.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://professional.diabetes.org\&sz=32)

ADA Clinical Guidelines



Cấu trúc có thể gồm:

**Medical Knowledge Graph**

Biểu diễn các mối liên hệ như bệnh — triệu chứng — xét nghiệm — thuốc — nguy cơ — biến chứng.

**Medical RAG**

Truy xuất những đoạn kiến thức đã kiểm duyệt phù hợp với ca đang được xem xét. Nguồn và phiên bản được lưu nội bộ, không cần hiển thị trích dẫn cho người dùng.

**Deterministic Medical Tools**

Các hàm kiểm tra đơn vị, tính toán chỉ số, phân tích xu hướng, phát hiện ngưỡng cảnh báo và kiểm tra các điều kiện có thể biểu diễn thành quy tắc.

Đây là cách kết hợp ba khả năng khác nhau:

**LLM để hiểu và suy luận; Knowledge Engine để cung cấp kiến thức; Rule Engine để kiểm soát các điều kiện có thể kiểm chứng.**

Không nên kỳ vọng chỉ fine-tune một model là có thể tạo ra một hệ thống đủ an toàn cho mọi tình huống y tế.

# **7. Lựa chọn công nghệ**

Mình đề xuất stack ban đầu như sau:

| Thành phần                | Công nghệ                                             |
| ------------------------- | ----------------------------------------------------- |
| Backend                   | Python + FastAPI                                      |
| Multi-Agent Orchestration | LangGraph                                             |
| Clinical Reasoning        | Một LLM mạnh làm Orchestrator                         |
| Specialist Agents         | LLM được điều phối theo từng tác vụ                   |
| Database                  | PostgreSQL                                            |
| Vector Search             | pgvector                                              |
| Knowledge Graph           | Neo4j (tùy chọn ở giai đoạn sau)                      |
| Medical Rule Engine       | Python, quy tắc versioned và bộ kiểm thử              |
| Memory                    | PostgreSQL + bộ nhớ hội thoại có cấu trúc             |
| Cache / Queue             | Redis                                                 |
| Frontend                  | Web hoặc ứng dụng mobile                              |
| Monitoring                | OpenTelemetry, audit logs, hệ thống đánh giá lâm sàng |

Không cần một model riêng cho mỗi agent. Giai đoạn đầu, một model mạnh có thể thực hiện nhiều vai trò dựa trên công cụ, prompt và trạng thái khác nhau. Chỉ tách model khi có bằng chứng rằng việc đó cải thiện chất lượng, tốc độ hoặc chi phí.

## **Thiết kế trạng thái suy luận**

Ví dụ một cấu trúc dữ liệu chung mà Orchestrator và các agent cùng sử dụng:

```
{
  "scope": "diabetes",
  "intent": "glucose_assessment",
  "triage": {
    "level": "assessment_needed",
    "red_flags": []
  },
  "patient_context": {
    "diabetes_type": "unknown",
    "medications": [],
    "confirmed_facts": []
  },
  "observations": [
    {
      "type": "blood_glucose",
      "value": 240,
      "unit": "unknown",
      "timing": "unknown"
    }
  ],
  "missing_information": [
    "glucose_unit",
    "meal_timing",
    "current_symptoms"
  ],
  "next_action": "ask_clarification",
  "required_specialists": [
    "diagnosis"
  ],
  "safety_verified": false
}
```

Đối với các tình huống nguy hiểm, Safety Gate phải có quyền dừng luồng thông thường để trả về hướng dẫn cấp cứu. Clinical Verifier không chỉ kiểm tra câu chữ mà phải kiểm tra nội dung có thể gây hại, ví dụ tự ý thay đổi liều insulin hoặc bỏ thuốc.

# **8. Xây dựng theo từng giai đoạn**

## **01**

**MVP — Diabetes Clinical Chat**

Xây Scope Gate, Triage Engine, Orchestrator, 4 agent chuyên môn, kho kiến thức kiểm duyệt và Clinical Verifier. Bắt đầu bằng câu hỏi văn bản và hồ sơ phiên làm việc. Không tự kê đơn hoặc thay đổi điều trị.

## **02**

**Patient-Aware Intelligence**

Bổ sung hồ sơ bệnh nhân, trí nhớ dài hạn có đồng ý, đọc kết quả xét nghiệm, phân tích HbA1c và đường huyết theo thời gian. Tăng khả năng nhận biết dữ liệu thiếu và dữ liệu mâu thuẫn.

## **03**

**Advanced Clinical Intelligence**

Tích hợp thiết bị CGM, hỗ trợ nhiều nhóm bệnh nhân, cá nhân hóa giải thích và theo dõi mục tiêu do bác sĩ thiết lập. Bổ sung cơ chế chuyển ca cho nhân viên y tế.

## **04**

**Clinical Validation & Deployment**

Kiểm thử với ca lâm sàng do chuyên gia đánh giá, thử nghiệm trong môi trường có giám sát, đánh giá bảo mật và các yêu cầu pháp lý trước khi cung cấp cho người bệnh thực tế.

# **9. Làm thế nào biết hệ thống thực sự thông minh?**

Không nên đánh giá chủ yếu bằng việc câu trả lời có tự nhiên hay giống bác sĩ hay không. Phải đánh giá được **chất lượng quyết định**.

Mình đề xuất xây dựng bộ kiểm thử tình huống gồm ca thông thường, ca thiếu dữ liệu, ca có thông tin mâu thuẫn, ca có nguy cơ cấp cứu, ca liên quan đến thuốc và ca nằm ngoài phạm vi Đái tháo đường.

Các chỉ tiêu quan trọng là mức độ bỏ sót tình huống nguy hiểm, độ chính xác của thông tin chuyên môn, khả năng đặt câu hỏi phù hợp, tỷ lệ đưa ra khuyến nghị không an toàn, khả năng từ chối kết luận khi thiếu dữ liệu và sự nhất quán qua nhiều lượt trò chuyện.

Khi thử nghiệm, những lỗi như bỏ sót cấp cứu hoặc đưa ra chỉ dẫn dùng thuốc nguy hiểm phải được coi là lỗi nghiêm trọng và cần sửa trước khi triển khai.

## **Đề xuất kiến trúc cuối cùng**

**Diabetes Clinical Cognitive Engine**

7 thành phần AI logic + 3 hệ thống nền tảng

Orchestrator

Điều phối suy luận

Clinical Interview

Khai thác bệnh sử

Diagnosis

Đánh giá chẩn đoán

Treatment

Kiến thức điều trị

Lifestyle

Dinh dưỡng, vận động

Complications

Nguy cơ, biến chứng

Clinical Verifier

Kiểm tra kết luận

Safety Gate

Phân loại nguy cơ

Patient Memory

Bộ nhớ bệnh nhân

Knowledge Engine

Tri thức và quy tắc

**Quan điểm thiết kế mình ưu tiên:** Đừng cố tạo 10 agent cùng tranh luận với nhau để trông giống một bộ não. Hãy tạo một vòng lặp lâm sàng thông minh, có trạng thái rõ ràng, có thể sử dụng công cụ, biết hỏi thêm, biết dừng khi thiếu thông tin và có cơ chế kiểm tra độc lập.

Đối với dự án này, mình sẽ chọn **một Orchestrator mạnh + các agent chuyên môn được kích hoạt có điều kiện + hệ thống luật y khoa + bộ nhớ bệnh nhân** làm kiến trúc cốt lõi. Đây là nền tảng hợp lý để phát triển từ một trợ lý chuyên về Đái tháo đường thành hệ thống hỗ trợ quyết định lâm sàng, trong khi vẫn giữ các quyết định chẩn đoán và điều trị quan trọng dưới sự giám sát của nhân viên y tế.