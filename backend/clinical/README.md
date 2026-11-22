# DCIS — lớp lâm sàng (Bước 1–6)

```
POST /api/chat/stream
  └─ SafetyGateEngine         luật YAML (Bước 3) — có thể DỪNG luồng          safety/
       └─ ClinicalEngine      LangGraph (Bước 4)                                graph.py
            extract     parser tất định nhiều lượt → Facts, ClinicalState      extract/parser.py
            understand  LLM (Ollama): ý định, phạm vi, cấp cứu lớp 2            understand.py, llm.py
            orchestrate chính sách tất định: hỏi / gọi mô hình / trả lời       orchestrator.py
                        └ Clinical Interview: hỏi gì, thứ tự, khi nào thôi hỏi  interview.py
         → Composer      mẫu tất định cho câu có số; LLM + bộ kiểm số cho kiến thức   composer.py, guard.py
                         kiến thức: RAG (BM25 + vector, pgvector) — Bước 6           knowledge/
```

## Phân công giữa LLM và phần tất định

| Việc | Ai làm | Lý do |
|---|---|---|
| Số, đơn vị, thời điểm đo, tuổi, giới, BMI, trạng thái bệnh | **Parser tất định** | Thử với qwen3: câu "đường huyết 240" → LLM tự điền "mg/dL" dù người dùng không nói |
| Mức khẩn cấp | **Luật** (Bước 3), LLM chỉ được **nâng** | Luật kiểm chứng được; LLM bắt cách diễn đạt luật chưa có |
| Ý định, phạm vi | LLM, dự phòng từ khoá | Ngôn ngữ tự do; sai ý định ít nguy hiểm hơn sai số |
| Hỏi gì / có gọi mô hình không | **Orchestrator tất định** | Dễ kiểm thử, giải thích khi bảo vệ |
| Kết quả nguy cơ, đánh giá chỉ số | **Công cụ/mô hình + mẫu câu** | Số không đi qua LLM |
| Câu trả lời kiến thức | LLM + **bộ kiểm số** | Câu chứa số không có nguồn (người dùng nói, công cụ tạo, ngưỡng tham chiếu) bị bỏ |

## LLM

- Ollama trên máy (quyết định 22/11: local, dữ liệu không rời máy). Model mặc định `qwen3:4b-instruct` (máy 16 GB RAM;
  đổi bằng `DCIS_LLM_MODEL`). Khoảng 1,5–2 giây mỗi lời gọi phân loại trên M1 Pro.
- `DCIS_LLM=off` hoặc Ollama không chạy → engine vẫn trả lời bằng từ khoá + mẫu; trace ghi rõ.
- Test không gọi LLM thật (`backend/tests/conftest.py` đặt `DCIS_LLM=off`; test cần LLM dùng `ScriptedLLM`).

## Lớp an toàn thứ hai (LLM)

Đo riêng trên 223 ca: phát hiện 46/84 ca cấp cứu, báo nhầm 5/92 — kém xa luật khi đứng một mình, nhưng bắt được 5/6 ca
luật bỏ sót ở lần chạy mù. Chi tiết: [safety/README.md](safety/README.md).

## Hội thoại nhiều lượt

API không lưu phiên (chưa có DB): mỗi lượt parser đọc lại mọi tin nhắn người dùng trong `history` (≤ 10). Câu trả lời
ngắn được gắn vào chỉ số trước đó ("Đơn vị là mmol/L", "Đo lúc đói"); nút trả lời nhanh (`clarify`) là **câu trả lời**
vì giao diện gửi nguyên văn nút. Lượt trước hệ thống đang hỏi → tin nhắn ngắn giữ ý định cũ (không gọi LLM).
Safety Gate cũng dùng ngữ cảnh này: "45" rồi "Đơn vị là mmol/L" → 810 mg/dL → cấp cứu.

## Ca kiểm chứng "xong khi" (REBUILD Bước 4)

- "Đường huyết của tôi là 240, có nguy hiểm không?" → hỏi đã chẩn đoán chưa + đo lúc nào (nút trả lời). Không hỏi đơn
  vị vì 240 chắc chắn là mg/dL (> 60) — không hỏi thứ đã biết.
- "Tôi 45 tuổi, BMI 29, HbA1c 5,9%, đường huyết lúc đói 105 mg/dL…" → hỏi giới tính → gọi `t2d_risk_5y` (có HbA1c),
  diễn giải "ước tính, KHÔNG phải chẩn đoán", "tương quan, không phải nguyên nhân".

## Clinical Interview (Bước 5)

`interview.py` quyết định hỏi gì; Orchestrator gọi nó cho ý định `glucose_reading` và `risk_assessment`/`diagnosis_question`.

**Bảng thông tin bắt buộc**

| Ý định | Thông tin | Hỏi khi |
|---|---|---|
| glucose_reading | số đo, đơn vị (nếu 20–60 không đơn vị) | luôn (chặn — không có thì không đánh giá được) |
| | trạng thái bệnh, thời điểm đo | câu trả lời **đổi được kết luận** (xem dưới) |
| glucose_reading (HbA1c) | trạng thái bệnh | luôn: chưa mắc → ngưỡng chẩn đoán; đã mắc → mục tiêu < 7% |
| risk / diagnosis | biến của biến thể tối thiểu của **mô hình sẽ gọi** (`T2DRiskTool.missing_inputs`; có HbA1c → mô hình 5 năm, không → mô hình TQ) | luôn (chặn) |
| | HbA1c | tùy chọn, chỉ đi kèm câu bắt buộc và khi FPG nằm trong miền mô hình 5 năm |

**Giá trị thông tin.** Với một chỉ số đường huyết, `outcome_spread` thử mọi câu trả lời có thể (trạng thái × thời điểm)
qua `glucose_conclusion` — đúng các hàm phân loại Composer dùng để trả lời — và đếm số kết luận khác nhau. Slot chỉ cho
1 kết luận thì không hỏi (ghi trace "Không hỏi …"). Ví dụ:

| Chỉ số | Đã biết | Hỏi | Lý do |
|---|---|---|---|
| 240 | — | trạng thái, thời điểm | chưa mắc + đói → ngưỡng chẩn đoán; ngẫu nhiên → "≥ 200, đi khám"; đã mắc → trên mục tiêu |
| 240 | type 2 | không hỏi gì | > 180: cao hơn cả mục tiêu trước ăn lẫn sau ăn, đo lúc nào cũng vậy |
| 150 | type 2 | thời điểm | đói: trên mục tiêu (80–130); sau ăn: đạt (< 180) |
| 66 | — | không hỏi gì | < 70 là hạ đường huyết, xử lý như nhau |

Thứ tự: nhiều kết luận hơn trước; bằng nhau thì câu có nút trước. Với mô hình nguy cơ, đường huyết lúc đói hỏi trước vì
nó có thể kết thúc phỏng vấn (ở ngưỡng chẩn đoán → không cần mô hình; chưa từng đo → không ước tính được). Thiếu cả tuổi lẫn
giới thì gộp một câu, để 4 biến bắt buộc vừa trong một lượt (tối đa 3 câu/lượt). Nút trả lời nhanh lấy từ câu có nút xếp
cao nhất.

**Không hỏi lại.**
- Thông tin đã có trong bất kỳ tin nhắn nào thì không hỏi lại. Parser đọc lại cả hội thoại, nên đã có cân nặng thì chỉ hỏi
  chiều cao; đã có số đường huyết chưa rõ thời điểm thì chỉ hỏi "có phải đo lúc đói không".
- "Không biết / không nhớ / chưa đo…" gán vào slot có từ khoá cùng vế câu, hoặc vào các câu vừa hỏi mà chưa được trả lời.
  Từ đó thôi hỏi slot đó, kể cả khi người dùng nói ngay từ tin mở đầu ("mẹ không biết đo lúc nào").
- Người dùng bỏ qua cùng một câu 2 lần (tin nhắn không thêm thông tin nào) thì thôi hỏi câu đó.
- Thiếu thông tin thì trả lời với phần đã có:
  - Không rõ trạng thái bệnh: nêu cả hai cách hiểu.
  - Không rõ thời điểm đo: nêu kết luận theo từng thời điểm.
  - Thiếu biến bắt buộc của mô hình: `risk_incomplete`, nói rõ thiếu gì và cách có được.
- API không lưu phiên, nên "đã hỏi gì" suy từ tin nhắn trợ lý trong `history` (mỗi câu hỏi có `marker` cố định).

**Đo (`python -m eval.interview.run`).**
- Người dùng giả lập trả lời từ `profile` của ca; thông tin không có trong profile thì nói "không biết".
- Hai kiểu người dùng: `all` trả lời mọi câu được hỏi; `first` chỉ trả lời câu đầu, như bấm một nút trả lời nhanh.
- Ý định lấy từ ca (LLM giả), để đo riêng phần phỏng vấn.
- Bộ dev (31 ca) viết cùng code. Bộ mù (40 ca) do agent khác viết chỉ từ định dạng ca và định nghĩa câu trả lời, không xem code.

| Phiên bản | Bộ | Kiểu | Đúng loại trả lời | Kẹt (≥ 6 lượt) | Hỏi lại (lần / ca) | Lượt hỏi TB | Câu hỏi TB |
|---|---|---|---|---|---|---|---|
| Bước 4 | dev | all / first | 23/31 | 7 | 11/5 · 13/5 | 1,84 · 2,13 | 2,29 · 3,0 |
| Bước 4 | mù | all / first | 28/40 | 8 | 14/9 · 20/9 | 1,85 · 2,38 | 2,45 · 3,4 |
| **Bước 5, lần chạy đầu** | **mù** | all / first | **37/40** | **0** | **8/7 · 11/7** | **0,65 · 1,0** | **1,23 · 1,73** |
| Bước 5 (sau khi chỉnh) | dev | all / first | 31/31 | 0 | 0 | 0,52 · 0,74 | 1,0 · 1,32 |
| Bước 5 (sau khi chỉnh) | mù (đã dùng) | all / first | 40/40 | 0 | 0 | 0,57 · 0,85 | 1,12 · 1,55 |

Con số trung thực là **lần chạy đầu trên bộ mù**. Cả 10 lỗi ở lần đó đều do **parser chưa nhận ra cách nói**, không phải do
chính sách hỏi:
- "của t 185" bị hiểu là "type 185"
- "trước khi đi ngủ", "ăn tối xong khoảng 2 tiếng"
- "ko bị ĐTĐ", "Mình nam,", "Mẹ tôi 58 tuổi" (giới tính), "FPG"
- câu lo lắng/câu hỏi bị coi là đã chẩn đoán: "hay lo mình bị tiểu đường", "… phải không ạ?", "nguy cơ tiểu đường ko, nam 50t"

Các lỗi được sửa theo hướng tổng quát (mẫu cách nói, vế câu nghi vấn, quan hệ + tuổi, tiền sử gia đình), không chép câu.
Safety Gate chạy lại sau mỗi sửa ở bộ trích số: vẫn 0 bỏ sót trên cả ba bộ. Bộ mù phỏng vấn giờ đã dùng để chỉnh; lần sau cần
bộ mù mới.

Chạy thật với Ollama còn lộ thêm một lỗi mà LLM giả không thấy. qwen3 xếp "HbA1c 6,1% là sao" vào kiến thức chung rồi tự viết
"kiểm soát khá tốt… type 2", trong khi với người chưa chẩn đoán đó là khoảng tiền đái tháo đường. Cách sửa: tin nhắn có chỉ
số cụ thể (glucose hoặc HbA1c) thì luôn đi luồng đánh giá chỉ số, không để LLM trả lời tự do (`understand.has_reading`).

## Giới hạn (để các bước sau)

- Phỏng vấn chỉ cho chỉ số đường huyết/HbA1c và mô hình nguy cơ; thuốc, triệu chứng, biến chứng chưa có bảng slot (Bước 7).
- Người dùng chỉ bấm nút (`first`) cần trung bình 0,85 lượt hỏi, tối đa 3 lượt.
- RAG đã có (Bước 6, [knowledge/README.md](knowledge/README.md)); kiểm chứng đầy đủ câu trả lời ở Bước 8.
- Chưa lưu phiên/hồ sơ vào Postgres (Bước 9); Postgres hiện chỉ chứa chỉ mục tri thức.
