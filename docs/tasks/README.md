# Thẻ task cho agent (Antigravity)

Mỗi thẻ là **một việc giao cho một agent**. Thẻ tự đủ: agent đọc thẻ của mình và [PROMPT_FOR_AI.md](../PROMPT_FOR_AI.md)
(bối cảnh và ranh giới y khoa), không cần đọc thẻ khác.

## Quy ước chung cho mọi agent

1. **Nhánh riêng.** Tạo nhánh từ `feature/dcis-rebuild`:

   ```bash
   git switch -c task/<ID>-<tên-ngắn> feature/dcis-rebuild
   ```

   Commit nhỏ, kèm test. **Không push, không mở PR, không merge** — người điều phối làm việc này.
2. **Chỉ sửa file trong mục "Được sửa"** của thẻ. Cần sửa file khác thì dừng lại và ghi lý do vào báo cáo.
3. **Không sửa** `docs/HANDOFF.md`, `REBUILD.md`, `eval/README.md`.
   - Ghi chú tài liệu nằm trong README của chính module (thẻ ghi rõ file nào).
   - Người điều phối cập nhật HANDOFF sau khi merge.
4. **Trước khi báo xong:** mọi lệnh trong mục "Tiêu chí hoàn thành" phải đạt. Tối thiểu:

   ```bash
   .venv/bin/python -m pytest ml/tests backend/tests -q
   ```

   ```bash
   .venv/bin/python -m eval.report
   ```

   Có sửa frontend thì chạy thêm:

   ```bash
   cd frontend && npm test && npm run build
   ```

5. **Phải hỏi người dùng trước khi:**
   - tải dữ liệu hoặc model;
   - cài thư viện mới;
   - push, mở PR, viết lại lịch sử git;
   - xoá file không do mình tạo.
6. **Báo cáo khi xong** (dán vào cuối phiên):
   - nhánh và danh sách commit;
   - file đã sửa;
   - kết quả các lệnh kiểm tra (số test pass);
   - số liệu đo được, nếu thẻ yêu cầu;
   - việc chưa làm hoặc chưa chắc.

## Danh sách thẻ

| ID | Việc | Cỡ | Phụ thuộc | Cần hỏi người dùng |
|---|---|---|---|---|
| [T01](T01-release-cleanup.md) | Dọn lint, bỏ ảnh GPS khỏi git, sinh báo cáo phát hành | S | — | Viết lại lịch sử git (tuỳ chọn) |
| [T02](T02-risk-api.md) | API `POST /api/risk/evaluate` | S | — | — |
| [T03](T03-risk-page.md) | Trang "Đánh giá nguy cơ" | M | T02 | Thêm thư viện test frontend (tuỳ chọn) |
| [T04](T04-cgm-file-parser.md) | Parser file CGM (LibreView, Dexcom Clarity) | M | — | Lấy file mẫu định dạng thật |
| [T05](T05-cgm-upload-api.md) | API tải file CGM + chỉ số + dự báo | S | T04 | Cài `python-multipart` |
| [T06](T06-cgm-upload-ui.md) | Nút tải CGM + biểu đồ 24 giờ trên trang Theo dõi | M | T05 | — |
| [T07](T07-cgm-asymmetric-loss.md) | Loss bất đối xứng cho hạ đường huyết, xuất `glucose_forecast` 1.1.0 | M | — | — |
| [T08](T08-cn-risk-calibration.md) | Hiệu chỉnh mô hình Trung Quốc nhóm FPG 110–125 | M | — | — |
| [T09](T09-blind-sets.md) | Viết bộ đánh giá mù mới | M | — | — |
| [T10](T10-patient-auth.md) | Xác thực và phân quyền hồ sơ | L | T05, T06 nên xong trước | Chọn cách đăng nhập |
| [T11](T11-llm-layer-quality.md) | Cải thiện định tuyến agent, RAG ngoài phạm vi, báo nhầm | L | T09 | Chốt hành vi ca E027/E066 |
| [T12](T12-chat-monitoring.md) | Đưa chỉ số CGM và dự báo vào trò chuyện | M | T05, T07 | — |
| — | Mở PR `feature/dcis-rebuild` → `develop` | — | T01 | **Có**, người điều phối làm |

## Chạy song song

File bị nhiều thẻ đụng tới, nên **không chạy các thẻ này cùng lúc**:

| File | Thẻ |
|---|---|
| `backend/app/patients.py` | T05, T10 |
| `frontend/src/patient.ts`, `frontend/src/pages/Tracking.tsx` | T06, T10 |
| `frontend/src/main.tsx`, `frontend/src/style.css` | T03, T06 (chỉ thêm dòng; merge tay được) |
| `eval/report.py` | T07, T08 (mỗi thẻ sửa một hàm riêng; merge tay được) |
| `requirements.txt` | T05 |
| `backend/clinical/agents.py`, `understand.py`, `knowledge/search.py`, `verifier.py` | T11, T12 |

**Gợi ý chia đợt:**
- **Đợt 1** (song song được): T01, T02, T04, T07, T08, T09.
- **Đợt 2**: T03 (sau T02), T05 (sau T04).
- **Đợt 3**: T06 (sau T05), T12 (sau T05 và T07).
- **Đợt 4**: T10, T11 (T11 cần bộ mù của T09).

**T09 phải giao cho agent KHÔNG đọc code của dự án.** Đó là điều kiện để bộ mù còn "mù".
