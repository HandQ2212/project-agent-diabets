# Patient Memory & Monitoring (Bước 9)

**Chỉ dữ liệu demo/giả lập** (quyết định 22/11). Không có đăng nhập: id hồ sơ là UUID ngẫu nhiên, trình duyệt giữ trong
`localStorage`.

| File | Vai trò |
|---|---|
| `schema.sql` | `patients`, `consents`, `observations(value, unit, timing, source, measured_at, verification_level, consent_id)`, `medications`, `hypotheses`, `predictions(model, version, inputs_hash, inputs, output)`, `audit_log` |
| `store.py` | `PgPatientStore` (Postgres) và `MemoryPatientStore` (test, máy không có DB), cùng giao diện. `get_store()` chọn Postgres khi `DATABASE_URL` kết nối được |
| `link.py` | Nối hồ sơ với chat: bổ sung dữ kiện, Data Agent đọc lịch sử, lưu chỉ số/dự đoán, audit mỗi lượt |
| `demo.py` | Chuỗi đường huyết giả lập (có nhãn bất thường) + hồ sơ demo 45 ngày |
| `../monitoring.py` | Thống kê, xu hướng, mẫu lặp lại, Isolation Forest |
| `../../app/patients.py` | API `/api/patients/...` |

## Nguyên tắc

- **Đồng ý theo mục đích**, lưu cả lịch sử bật/tắt:
  - `store_health_data`: lưu chỉ số, thuốc, dự đoán.
  - `use_in_chat`: trợ lý dùng hồ sơ khi trò chuyện.
  - Rút đồng ý thì ghi mới bị chặn (403). Mỗi chỉ số trỏ tới bản ghi đồng ý đã cho phép lưu nó.
- **Nguồn + mức xác minh** cho mỗi chỉ số: tự nhập / tin nhắn → `self_reported`; máy đo / CGM → `device`; xét nghiệm →
  `lab_verified`.
- **Không đoán đơn vị.** Đường huyết thiếu đơn vị bị từ chối (422); mmol/L được quy về mg/dL khi lưu.
- **Giả thuyết của AI** nằm bảng `hypotheses`, không bao giờ thành dữ kiện. **Dự đoán** lưu kèm model, phiên bản,
  `inputs_hash` để audit.
- **Audit mọi thao tác:** tạo, sửa, đồng ý, thêm/xoá chỉ số, mỗi lượt chat (ý định, hành động, mức khẩn cấp, đã kiểm chứng
  chưa). Xoá hồ sơ xoá toàn bộ dữ liệu, nhật ký giữ dòng `delete_patient`.
- **Quyền của người dùng:** xuất toàn bộ dữ liệu (`/export`, nút trên trang Hồ sơ) và xoá vĩnh viễn.

## Nối với trò chuyện

`POST /api/chat/stream` nhận thêm `patient_id`.
- **Khi có `use_in_chat`:**
  - Trạng thái bệnh, tuổi, giới và thai kỳ trong hồ sơ lấp chỗ trống của dữ kiện hội thoại; điều người dùng vừa nói vẫn được
    ưu tiên. Vì vậy trợ lý **không hỏi lại** điều hồ sơ đã có, kể cả sang phiên mới.
    - Ví dụ: "Đường huyết của tôi 150 mg/dL" với hồ sơ típ 2 chỉ hỏi thời điểm đo, không hỏi đã chẩn đoán chưa.
  - Safety Gate cũng dùng hồ sơ (ví dụ ngưỡng riêng cho típ 1, thai kỳ).
  - Data Agent đọc tóm tắt 14 ngày đo gần nhất khi người dùng hỏi về "của tôi / dạo này / nhật ký".
- **Khi có `store_health_data`:** chỉ số đường huyết có đơn vị chắc chắn trong tin nhắn hiện tại, và kết quả mô hình nguy cơ,
  được lưu (nguồn `user_message`). Trace ghi "Đã lưu vào hồ sơ…".

## Theo dõi (`monitoring.py`)

1. **Mô tả:** tỉ lệ **lần đo** theo khoảng ADA (< 54, 54–69, 70–180, 181–250, > 250 mg/dL). Với SMBG đây không phải "thời
   gian trong khoảng" của CGM. Kèm trung bình, SD, hệ số biến thiên (ADA: ổn định khi ≤ 36%), theo từng thời điểm đo.
2. **Xu hướng và mẫu lặp lại (tất định):**
   - Độ dốc đường huyết lúc đói/trước ăn theo tuần (hồi quy tuyến tính, khoảng tin cậy 95%; khoảng chứa 0 thì nói "chưa rõ").
   - 14 ngày gần nhất so với 14 ngày trước.
   - Hạ đường huyết lặp lại (≥ 2 lần < 70 trong 7 ngày); lúc đói cao lặp lại (≥ 3 lần > 130); dao động lớn (CV > 36%).
3. **Lần đo khác thói quen (Isolation Forest),** học trên chuỗi của chính người đó, cần ≥ 20 lần đo.
   - Đặc trưng: log giá trị, lệch so với trung vị cùng thời điểm đo, chênh với lần trước, giờ trong ngày (sin/cos), thời
     điểm đo.
   - "Khác thói quen" ≠ nguy hiểm: có thể do ghi nhầm đơn vị, máy đo, ốm, bữa ăn. Mức nguy hiểm thuộc lớp 2 và Safety Gate.

**Đánh giá phát hiện bất thường (`python -m eval.monitoring.run`).** Không có dữ liệu thật có nhãn, nên dùng chuỗi **giả lập**
(`demo.simulate_series`): 60 ngày, 2–4 lần đo/ngày, 5 loại bất thường cài sẵn.
- Lỗi máy (×1,8–2,5).
- Gõ nhầm 8,3 mmol/L thành "83".
- Ngày ốm (+60–120).
- Hạ đường huyết đơn lẻ.
- Đo lúc 2–4 giờ sáng.

Ngưỡng chọn trên 100 chuỗi dev (tối đa F1), báo cáo trên 200 chuỗi test khác seed:

| Phương pháp | AUROC | Precision | Recall | F1 | Recall theo loại (lỗi máy / nhầm đơn vị / ốm / hạ / giờ lạ) |
|---|---|---|---|---|---|
| **Isolation Forest** (dùng) | **0,983** | 0,779 | 0,744 | **0,761** | 0,96 / 0,69 / 0,57 / 0,93 / 0,56 |
| Isolation Forest, bỏ "chênh với lần trước" | 0,982 | 0,755 | 0,754 | 0,754 | 0,91 / 0,66 / 0,52 / 0,91 / 0,78 |
| z-score bền theo thời điểm đo (mốc) | 0,901 | 0,746 | 0,626 | 0,681 | 0,91 / 0,75 / 0,53 / 0,91 / **0,01** |

Isolation Forest hơn mốc chủ yếu nhờ bắt được kiểu "đo giờ lạ", điều mà một ngưỡng trên giá trị không thể làm. Ngày ốm và
nhầm đơn vị là khó nhất, vì giá trị vẫn nằm trong khoảng thường gặp. **Giới hạn:** chuỗi giả lập do chính nhóm thiết kế, nên
con số chỉ cho thấy phương pháp hoạt động trên giả định của bộ sinh dữ liệu, chưa phải hiệu năng trên người thật.

## Giao diện

- **Hồ sơ:** tạo hồ sơ hoặc hồ sơ demo; hai công tắc đồng ý; thông tin nền; thuốc (chỉ ghi lại, không gợi ý liều); xuất JSON;
  xoá.
- **Theo dõi:** thêm lần đo (bắt buộc chọn đơn vị); thẻ thống kê; biểu đồ SVG có dải 70–180, màu theo khoảng, viền cho lần đo
  khác thói quen; xu hướng; mẫu lặp lại; HbA1c; bảng lần đo có nút xoá.
- Chat tự gửi `patient_id`; máy chủ chỉ dùng hồ sơ khi đã có đồng ý.

## CGM và dự báo (Bước 10)

Lần đo nguồn `cgm` (96 điểm/ngày) không đi vào thống kê và Isolation Forest ở trên, vì các phần đó thiết kế cho lần đo rời
rạc. CGM đi sang `GET /api/patients/{id}/forecast`, xem [ml/forecast/README.md](../../../ml/forecast/README.md).

## Giới hạn

- Không có xác thực người dùng: chỉ phù hợp demo. Ai có id hồ sơ đều đọc được.
- Lần đo lưu từ chat lấy thời điểm "bây giờ" (thời điểm đo trong ngày — lúc đói/sau ăn — được cập nhật nếu người dùng trả lời
  ở lượt sau, trong 6 giờ).
- Data Agent chỉ dùng tóm tắt 14 ngày, chưa truy vấn tự do lịch sử thuốc hay bữa ăn.
