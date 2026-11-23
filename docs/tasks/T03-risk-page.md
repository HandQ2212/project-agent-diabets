# T03 — Trang "Đánh giá nguy cơ"

**Mục tiêu:** người chưa mắc ĐTĐ nhập chỉ số và xem nguy cơ mắc típ 2 trong 3 hoặc 5 năm, kèm yếu tố đóng góp.
**Cỡ:** M. **Phụ thuộc:** T02 đã merge (`POST /api/risk/evaluate`).

## Hiện trạng (đọc trước)

- Frontend React 18 + Vite, router dạng hash. Danh sách trang nằm trong `ROUTES` của `frontend/src/main.tsx`.
- Trang mẫu nên theo: `frontend/src/pages/Profile.tsx`, `Tracking.tsx`.
  - Gọi API như `frontend/src/patient.ts`.
  - Class CSS có sẵn trong `frontend/src/style.css`: `card`, `field`, `form-row`, `stats`, `warn`; có sáng/tối.
- **Đặc tả API:** xem [T02](T02-risk-api.md).
- **Mô hình chỉ dùng các biến sau.** Không thêm ô cho biến khác vào phần tính toán:
  - Bắt buộc: tuổi, giới, chiều cao + cân nặng (tự tính BMI), FPG kèm đơn vị mg/dL hoặc mmol/L.
  - Tuỳ chọn: HbA1c (có thì dùng mô hình 5 năm); huyết áp tâm thu/tâm trương, cholesterol toàn phần, triglycerid, ALT.

## Được sửa

`frontend/src/pages/RiskAssessment.tsx` (mới), `frontend/src/risk.ts` (mới: kiểu dữ liệu, gọi API, hàm thuần),
`frontend/src/main.tsx` (thêm một route `risk` + mục menu), `frontend/src/style.css` (chỉ thêm class mới ở cuối),
`frontend/tests/risk.test.ts` (mới).

## Không được sửa

Backend, các trang khác, class CSS đã có.

## Đặc tả giao diện

1. **Form.**
   - Mọi ô số có `inputMode="decimal"`, chấp nhận dấu phẩy.
   - FPG bắt buộc chọn đơn vị. BMI tự tính và hiển thị.
   - Ô tuỳ chọn đặt trong `<details>`.
2. **Tiền sử gia đình:**
   - **Không phải biến của mô hình nào.**
   - Nếu có ô này thì chỉ dùng trong phần lời khuyên, ghi rõ "chưa được tính vào ước tính".
   - Không gửi lên API như một biến.
3. **Kết quả.**
   - Phần trăm nguy cơ kèm khoảng (`interval`) và mốc thời gian (`horizon_years`); tên mô hình đã dùng.
   - Thanh ngang thể hiện %.
     - **Không tự đặt ngưỡng "Thấp / Trung bình / Cao" theo trí nhớ.**
     - Muốn có nhãn mức thì phải ghi nguồn ngưỡng trong code. Không có nguồn thì chỉ hiện % và so với tỉ lệ nền của dữ liệu
       huấn luyện (hỏi người điều phối lấy số).
   - **Top 5 yếu tố:** thanh ngang theo `explanations[].contribution`, màu khác nhau cho tăng/giảm.
     - Nhãn trục: "đóng góp so với người trung bình trong dữ liệu".
     - Không gọi là "nguyên nhân" (tương quan ≠ nhân quả).
   - Luôn hiện `population_warning` và câu "Đây là ước tính nguy cơ, không phải chẩn đoán".
   - **Bị từ chối (422):** hiện nguyên thông điệp tiếng Việt từ API. Với ngưỡng chẩn đoán, câu từ API đã khuyên xét nghiệm
     xác nhận.
4. **Lời khuyên bước tiếp theo:** chỉ dùng câu đã có nguồn trong kho tri thức (`backend/clinical/knowledge/corpus*.yaml`).
   Không tự viết lời khuyên y khoa mới.
5. **Trình bày:**
   - Rộng 375 px không bị cuộn ngang.
   - Biểu đồ SVG có `role="img"` và `aria-label`.
   - Đọc được ở chế độ tối.

## Kiểm thử

- Repo chưa có thư viện test component.
- Đặt logic (tính BMI, quy đổi mmol/L ↔ mg/dL **dùng hệ số 18,016 đã có ở backend `tools/units.py`**, dựng payload) trong
  `risk.ts` dưới dạng hàm thuần, rồi test bằng `node --test` như `frontend/tests/stream.test.ts`.
- Muốn thêm Vitest/Testing Library thì **hỏi người dùng trước**.

## Tiêu chí hoàn thành

- `cd frontend && npm test && npm run build` pass.
- Mở `#/risk` trên dev server: ca hợp lệ ra %; ca FPG 130 mg/dL ra thông điệp từ chối; xem được ở 375 px và chế độ tối.
- Báo cáo kèm 2 ảnh chụp: kết quả hợp lệ và ca bị từ chối.
