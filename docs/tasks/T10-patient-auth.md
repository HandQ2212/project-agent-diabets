# T10 — Xác thực và phân quyền hồ sơ

**Mục tiêu:** chỉ chủ hồ sơ mới đọc/ghi được hồ sơ của mình. Hiện ai có id hồ sơ (UUID lưu trong `localStorage`) đều đọc được.
**Cỡ:** L. **Phụ thuộc:** nên làm sau T05 và T06, vì cùng sửa `patients.py`, `patient.ts`, `Tracking.tsx`.

## Phải hỏi người dùng trước khi code

Chọn một cách xác thực, mỗi cách có đánh đổi:
- **(a) Mã truy cập bí mật mỗi hồ sơ.** Đơn giản, không cần tài khoản. Mất mã là mất hồ sơ.
- **(b) Tài khoản email + mật khẩu.** Cần băm mật khẩu và quy trình quên mật khẩu.
- **(c) Đăng nhập qua nhà cung cấp OAuth.** Cần đăng ký ứng dụng với nhà cung cấp; người dùng phải tự tạo khoá.

Không tự tạo tài khoản ở dịch vụ bên ngoài.

## Hiện trạng (đọc trước)

- `backend/clinical/memory/README.md`: nguyên tắc đồng ý, audit, quyền xuất và xoá.
- `backend/app/patients.py`: mọi route nhận `pid` trên đường dẫn, không kiểm người gọi.
- `backend/clinical/memory/store.py` và `schema.sql`: `PgPatientStore` và `MemoryPatientStore` có cùng giao diện.
- Chat (`POST /api/chat/stream` trong `backend/app/main.py`) nhận `patient_id` và dùng hồ sơ khi có đồng ý `use_in_chat`
  (`backend/clinical/memory/link.py`).
- `backend/app/limiter.py`: giới hạn tốc độ trong bộ nhớ (60 yêu cầu/phút).

## Được sửa

`backend/app/patients.py`, `backend/app/main.py` (chỉ chỗ nhận `patient_id`), `backend/clinical/memory/store.py`,
`schema.sql`, `link.py`, `frontend/src/patient.ts`, `frontend/src/pages/Profile.tsx`, `frontend/src/useChat.ts`, test
tương ứng, `backend/clinical/memory/README.md`.

## Yêu cầu

1. **Mọi route `/api/patients/{pid}/...` và chat có `patient_id` đều kiểm quyền.**
   - Sai quyền → 404, không phải 403, để không lộ hồ sơ có tồn tại hay không.
   - Lần thử sai được ghi audit.
2. **Bí mật lưu dạng băm**, so sánh thời gian hằng. Không ghi bí mật vào log, audit hay trace.
3. **Giữ nguyên** đồng ý theo mục đích, audit, xuất và xoá dữ liệu. Hồ sơ demo vẫn tạo được.
4. **Thêm giới hạn tốc độ riêng** cho các route xác thực.
5. Có **bước chuyển đổi** cho hồ sơ demo cũ đang nằm trong `localStorage`.

## Tiêu chí hoàn thành

- **Test:**
  - không có bí mật → 404;
  - sai bí mật → 404 và có dòng audit;
  - đúng → 200;
  - chat dùng `patient_id` người khác → không dùng hồ sơ đó;
  - xuất dữ liệu chỉ cho chủ hồ sơ.
- `pytest` toàn bộ pass; frontend `npm test && npm run build` pass.
- **Thử tay hai trình duyệt:** trình duyệt B không xem được hồ sơ của A.
