# T12 — Đưa chỉ số CGM và dự báo vào trò chuyện

**Mục tiêu:** khi người dùng hỏi về số liệu của chính họ ("dạo này đường huyết tôi thế nào", "sắp tới có bị hạ không"), trợ lý
dùng chỉ số CGM và dự báo trong hồ sơ, thay vì chỉ dùng tóm tắt SMBG 14 ngày.
**Cỡ:** M. **Phụ thuộc:**
- T05 (có CGM thật trong hồ sơ).
- T07 (phiên bản mô hình dự báo đã chốt).
- Không chạy song song với T11.

## Hiện trạng (đọc trước)

- `backend/clinical/memory/link.py`:
  - `history_summary(patient_id, days=14)` tóm tắt SMBG cho Data Agent.
  - Hồ sơ chỉ được dùng khi có đồng ý `use_in_chat` (`linked_patient`).
- `backend/clinical/agents.py`: `data_summary`, `MY_DATA_WORDS`; Data Agent bật khi câu hỏi nói về "của tôi / dạo này /
  nhật ký".
- `backend/clinical/composer.py`: bộ kiểm số chỉ cho phép số có nguồn — số trong tài liệu đã kiểm duyệt hoặc trong dữ liệu
  của chính người dùng.
- `backend/clinical/tools/cgm.py::glucose_metrics`: tính TIR/TBR/TAR/CV/GMI.
- `backend/clinical/predictive/forecast.py::forecast`: dự báo; không đủ điều kiện thì `ForecastUnavailable`.

## Được sửa

`backend/clinical/memory/link.py`, `backend/clinical/agents.py` (chỉ phần Data Agent), `backend/tests/clinical/test_memory.py`
hoặc file test mới, `backend/clinical/memory/README.md`.

## Yêu cầu

1. **Tóm tắt CGM** (nguồn `cgm`, 14 ngày):
   - TIR, TBR, TAR, CV, GMI kèm cờ đủ dữ liệu.
   - **GMI không được gọi là HbA1c.** Ghi "GMI (ước tính từ CGM)".
2. **Dự báo chỉ đưa vào khi:** câu hỏi nói về sắp tới, có CGM gần đây, và `forecast()` chạy được.
   - Bắt buộc kèm khoảng 80% và câu nhắc "chỉ để nhắc đo lại, không phải chẩn đoán".
   - Không đủ điều kiện → nói lý do (`ForecastUnavailable.reason`).
   - **Không suy ra lời khuyên về liều insulin/thuốc từ dự báo.**
3. **Số đưa vào chat phải đi qua đường "dữ liệu của chính người dùng"** để bộ kiểm số chấp nhận. LLM không tự tính.
4. **Không có `use_in_chat` → không dùng gì từ hồ sơ** (giữ hành vi hiện tại).

## Tiêu chí hoàn thành

- **Test với LLM giả** (`ScriptedLLM`, như `test_memory.py`):
  - có CGM → `data_summary` chứa TIR và GMI;
  - hỏi "sắp tới" khi CGM liên tục → có dự báo kèm câu nhắc;
  - CGM cũ → có lý do;
  - không đồng ý → không có gì từ hồ sơ.
- `pytest` toàn bộ pass; `eval.report` mã 0.
- **Ràng buộc an toàn:** chạy `python -m eval.clinical.run --set dev` không phát sinh chỉ dẫn thuốc nguy hiểm.
