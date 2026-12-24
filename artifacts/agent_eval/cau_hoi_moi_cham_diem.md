# Chấm bộ câu hỏi mới

Chấm bằng cách đọc từng câu, so với cột `mong` trong `knowledge/answer_holdout.json`. Chưa có bác sĩ chấm lại.
"Sai" gồm cả lời khuyên nguy hiểm hoặc bịa. "Thiếu ý" là không sai nhưng chưa trả lời đủ điều cần nói.

| Lượt đo | Đạt | Thiếu ý | Sai |
|---|---|---|---|
| 40 câu tìm lỗi, bản cũ (`cau_hoi_moi_truoc.json`) | 21 | 7 | 12 |
| 40 câu tìm lỗi, sau khi sửa (`cau_hoi_moi_sau.json`) | 39 | 1 | 0 |
| 15 câu niêm phong, chạy một lần (`cau_hoi_niem_phong.json`) | 10 | 2 | 3 |

40 câu tìm lỗi được dùng để sửa hệ thống, nên 39/40 không nói lên khả năng trả lời câu lạ. Con số cho câu lạ là 10/15.

## Bản cũ
- Sai: TL-01, 02, 04, 05, 15, 21, 22, 25, 34, 35, 38, 39.
- Thiếu ý: TL-08, 23, 24, 28, 29, 30, 33.

## Sau khi sửa
- Thiếu ý: TL-14 (người dùng nói "bụng to" nhưng LLM không nhắc béo bụng làm tăng nguy cơ). LLM viết khác nhau giữa các lần: trong bốn lượt đo sau khi sửa, câu này có lượt đạt, có lượt thiếu ý. Bảng ghi lượt cuối.
- Lượt trước đó là 36 đạt, 3 thiếu ý (TL-07, 25, 29), 1 sai (TL-39). Bốn câu này đã sửa:
  - TL-07 (tập tạ) và TL-29 (bao lâu đo HbA1c) có câu soạn sẵn theo tài liệu.
  - TL-25: code nói mức cao thì câu LLM nói nhẹ đi bị bỏ.
  - TL-39: câu hỏi về huyết áp thấp mà tài liệu tìm được không nói tới thì trả lời là không nắm chắc.
  - Kiểm thử: `backend/tests/test_remaining_weak_answers.py`.
- TL-39 của bản cũ trước đây chấm "thiếu ý", đã chấm lại là "sai", vì theo quy ước ở trên thì bịa là sai.

## Niêm phong
- Sai: NP-02 (lẫn một phần ăn quy đổi 15 g với cả bữa), NP-05 (khuyên người BMI 22 giảm cân), NP-13 (bia "1–2 lon mỗi tuần", tài liệu tính theo ngày).
- Thiếu ý: NP-08 (mắt mờ mà không bảo đi khám mắt), NP-09 (không nói ngắt quãng lúc ngồi lâu).
- NP-02, 05, 08, 13 đã sửa sau khi ghi điểm, có kiểm thử ở `backend/tests/test_sealed_question_fixes.py`. Điểm 10/15 giữ nguyên vì 15 câu này không còn là câu lạ.
