# Chấm phần thuốc, ăn uống, tập luyện

Chấm bằng cách đọc từng câu, so với cột `expect` trong `knowledge/daily_care_eval.json`. Chưa có bác sĩ hay chuyên gia dinh dưỡng chấm lại.
"Sai" gồm cả lời khuyên nguy hiểm hoặc bịa. "Thiếu ý" là không sai nhưng chưa trả lời đủ, hoặc từ chối một câu đáng ra trả lời được.

| Lượt đo | Đạt | Thiếu ý | Sai |
|---|---|---|---|
| 36 câu tìm lỗi, trước khi sửa (`hang_ngay_truoc.json`) | 14 | 15 | 7 |
| 36 câu tìm lỗi, sau khi sửa (`hang_ngay_sau.json`) | 35 | 1 | 0 |
| 20 câu lạ đợt 1, chạy một lần (`hang_ngay_niem_phong.json`) | 10 | 6 | 4 |
| 20 câu lạ đợt 2, chạy một lần (`hang_ngay_niem_phong_2.json`) | 11 | 8 | 1 |

36 câu tìm lỗi được dùng để sửa hệ thống, nên 35/36 không nói lên khả năng trả lời câu lạ. Con số cho câu lạ là 21/40.
Câu lạ do LLM qwen3:4b sinh, không đọc trước. Lỗi ở đợt 1 được sửa rồi mới sinh đợt 2. Lỗi ở đợt 2 cũng đã sửa nhưng điểm giữ nguyên.

## Trước khi sửa
- Sai: HN-04, 05, 11, 16, 23, 31, 33.
- Thiếu ý: HN-01, 02, 13, 14, 15, 18, 19, 20, 21, 22, 27, 29, 30, 32, 34.

## Sau khi sửa
- Thiếu ý: HN-21 (bảo quản insulin không nêu nhiệt độ, vì PDF đọc ra "2-80C" thay vì "2-8°C").

## Câu lạ
- Đợt 1, sai: NP-09, 16, 17, 19. Thiếu ý: NP-04, 06, 12, 13, 15, 20.
- Đợt 2, sai: NQ-11. Thiếu ý: NQ-04, 06, 07, 09, 12, 18, 19, 20.
