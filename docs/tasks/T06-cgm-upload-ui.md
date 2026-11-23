# T06 — Giao diện tải CGM và biểu đồ 24 giờ

**Mục tiêu:** trên trang Theo dõi, người dùng tải file CGM lên, xem chỉ số CGM chuẩn và biểu đồ 24 giờ kèm dự báo.
**Cỡ:** M. **Phụ thuộc:** T05 đã merge.

## Hiện trạng (đọc trước)

- `frontend/src/pages/Tracking.tsx`:
  - `ForecastCard` hiển thị dự báo, `ForecastChart` vẽ SVG 6 giờ CGM + 2 điểm dự báo kèm khoảng 80%.
  - Có nút nạp CGM giả lập cho hồ sơ demo.
  - Phần thống kê SMBG phía dưới **không** dùng dữ liệu CGM.
- Kiểu dữ liệu và hàm gọi API ở `frontend/src/patient.ts` (`ForecastResponse`, `api.forecast`, `api.demoCgm`).
- **Đặc tả API upload:** xem [T05](T05-cgm-upload-api.md).
- **Màu vùng:** dùng `band()` trong `patient.ts` và biến màu sẵn có (`--ok`, `--warn`, `--danger`); đã có sáng/tối.

## Được sửa

`frontend/src/pages/Tracking.tsx`, `frontend/src/patient.ts`, `frontend/src/style.css` (chỉ thêm ở cuối),
`frontend/tests/cgm.test.ts` (mới, cho hàm thuần).

## Không được sửa

Backend; phần SMBG của trang Theo dõi (form thêm lần đo, thống kê, Isolation Forest).

## Đặc tả

1. **Nút "Tải lên dữ liệu CGM (.csv, .xlsx)"** trong thẻ dự báo.
   - `<input type="file" accept=".csv,.xlsx">`.
   - Gửi `FormData`. Có trạng thái đang tải; lỗi hiện thông điệp tiếng Việt từ API.
   - Thành công: hiện số dòng nhận/bỏ/trùng và các cảnh báo, rồi tải lại dữ liệu dự báo.
2. **Thẻ chỉ số CGM:** TIR, TBR < 70 và < 54, TAR > 180 và > 250, CV, GMI.
   - `sufficient = false` → hiện câu "chưa đủ 14 ngày / 70% thời gian, chỉ số chỉ để tham khảo".
3. **Biểu đồ 24 giờ.**
   - Nền ba vùng: < 70 đỏ, 70–180 xanh, > 180 vàng.
   - Đường CGM liền; đoạn dự báo **nét đứt** nối điểm cuối với +30 và +60 phút, kèm khoảng 80%.
   - Có `role="img"` + `aria-label` mô tả số liệu.
   - **Không dùng màu làm tín hiệu duy nhất:** vùng có nhãn chữ, dự báo phân biệt bằng nét đứt.
4. **Giữ nguyên câu cảnh báo dự báo** từ API (`caution`, `hypo_warning`). Không tự viết thêm lời khuyên y khoa.
5. **Không thêm thư viện vẽ biểu đồ.** Dùng SVG như `ForecastChart` hiện có; tách hàm tính toạ độ ra để test.

## Tiêu chí hoàn thành

- `npm test && npm run build` pass.
- **Thử tay với dev server:**
  - tải một file fixture của T04 vào hồ sơ có đồng ý;
  - tải file sai định dạng ra thông báo lỗi;
  - hồ sơ demo vẫn dùng được nút CGM giả lập;
  - xem ở 375 px và chế độ tối.
- Báo cáo kèm ảnh chụp.
