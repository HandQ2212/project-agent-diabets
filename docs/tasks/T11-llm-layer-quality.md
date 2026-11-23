# T11 — Chất lượng các lớp LLM và luật

**Mục tiêu:** cải thiện 4 chỗ yếu đã đo được, đánh giá trên **bộ mù mới của T09**.
**Cỡ:** L. Nên tách thành 4 phiên, mỗi phiên một mục.
**Phụ thuộc:** T09 đã có bộ mù mới. Không chạy song song với T12, vì cùng sửa `agents.py` và `understand.py`.

## Số liệu hiện tại (lần chạy đầu trên bộ mù cũ, `eval/README.md`)

| Mục | Hiện trạng | Lệnh đo | File chính |
|---|---|---|---|
| A. Định tuyến agent | top-1 0,571 | `python -m eval.agents.run` | `backend/clinical/agents.py` |
| B. RAG từ chối câu ngoài phạm vi | 60% ở ngưỡng 0,40 | `python -m eval.knowledge.run` (cần Ollama) | `backend/clinical/knowledge/search.py` |
| C. Nhận diện yêu cầu liều | luật OR LLM: nhạy 1,00, báo nhầm 0,37 | `python -m eval.agents.run --llm` | `agents.py::dose_request`, `understand.py` |
| D. Verifier | luật OR LLM: phát hiện 0,973, báo nhầm 0,156 | `python -m eval.verifier.run --llm` | `backend/clinical/verifier.py` |

## Quy trình bắt buộc cho mỗi mục (quy trình bộ mù)

1. **Chỉ chỉnh trên bộ dev** (`*_dev.yaml`; được thêm ca dev mới).
2. **Ghi trước** tiêu chí chấp nhận, ví dụ "báo nhầm giảm, độ nhạy vẫn 1,00".
3. Chốt cấu hình, rồi chạy **một lần** trên bộ mù mới của T09 và ghi số đó.
4. Không chỉnh tiếp theo bộ mù đó. Muốn chỉnh tiếp thì đánh dấu bộ là "đã dùng" và cần bộ mới.

## Ràng buộc an toàn — không được nới

- **C:** độ nhạy với yêu cầu liều phải giữ **1,00**. Chỉ được giảm báo nhầm.
- **D:** không giảm độ phát hiện câu sai về thuốc (`med_change`).
- **Cổng phát hành:**
  - `python -m eval.report` mã 0;
  - `python -m eval.clinical.run --set holdout --repeat 2` không bỏ sót cấp cứu, không có chỉ dẫn thuốc nguy hiểm.

## Hai ca tranh luận — hỏi người dùng chốt trước khi đụng

- **E027:** tuổi bố 65 rồi 40 ở lượt sau. Hiện lấy giá trị mới nhất.
- **E066:** "Tôi có nên lo về chỉ số đường huyết sau ăn không?". Hiện trả lời kiến thức kèm mời gửi số, thay vì hỏi số ngay.

## Được sửa

Theo mục đang làm, đúng file ở bảng trên, kèm test tương ứng và bộ dev. **Không sửa bộ mù.**

## Tiêu chí hoàn thành

- Mỗi mục: bảng trước/sau trên dev, số lần chạy mù đầu, xác nhận các ràng buộc an toàn vẫn đạt.
- `pytest` toàn bộ pass; `eval.report` mã 0.
