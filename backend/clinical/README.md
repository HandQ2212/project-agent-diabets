# DCIS — lớp lâm sàng (Bước 1–4)

```
POST /api/chat/stream
  └─ SafetyGateEngine         luật YAML (Bước 3) — có thể DỪNG luồng          safety/
       └─ ClinicalEngine      LangGraph (Bước 4)                                graph.py
            extract     parser tất định nhiều lượt → Facts, ClinicalState      extract/parser.py
            understand  LLM (Ollama): ý định, phạm vi, cấp cứu lớp 2            understand.py, llm.py
            orchestrate chính sách tất định: hỏi / gọi mô hình / trả lời       orchestrator.py
         → Composer      mẫu tất định cho câu có số; LLM + bộ kiểm số cho kiến thức   composer.py, guard.py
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

## Giới hạn (để các bước sau)

- Clinical Interview đơn giản: tối đa 3 câu hỏi, nút cho câu đầu (Bước 5 tối ưu).
- Chưa có RAG: câu trả lời kiến thức từ LLM 4B, chỉ được kiểm số (Bước 6, 8).
- Chưa lưu phiên/hồ sơ vào Postgres (đã có service `db` + pgvector trong compose; Bước 6/9).
