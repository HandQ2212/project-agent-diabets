# Safety Gate / Triage (Bước 3)

Chạy **trước mọi bước khác**, tất định, không gọi LLM. Có quyền **dừng luồng** và phát sự kiện `emergency`.

```
câu hỏi ─► TriageEngine.assess() ─► emergency (thật)     → banner + hướng dẫn + clarify → done   (engine KHÔNG chạy)
                                 ├► chỉ "có thể" cấp cứu → banner có điều kiện, engine trả lời
                                 ├► urgent               → "Cần xử lý ngay: …" ở đầu, engine trả lời
                                 └► assessment / routine → ghi trace, engine trả lời
```

| File | Vai trò |
|---|---|
| `rules/triage.yaml` | **Luật là dữ liệu**: phiên bản, nguồn y khoa, từ điển cụm từ, 32 luật (14 emergency, 9 urgent, 9 assessment_needed) |
| `triage.py` | Nạp + kiểm tra file luật (khoá lạ, nhóm từ/nguồn không tồn tại, luật cấp cứu thiếu banner → lỗi), chạy luật → `TriageResult` |
| `text.py` | So khớp tiếng Việt: có dấu/không dấu, viết tắt (`ko`, `dc`, `chích`=tiêm), phủ định, câu hỏi chung/sự kiện đã qua |
| `extract.py` | Trích số tối thiểu: glucose (đơn vị nói/suy ra/mơ hồ), HbA1c, ceton máu/niệu, máy báo HI/LO |
| `gate.py` | `SafetyGateEngine` bọc mọi `ChatEngine`; `get_engine()` đã dùng nó |

`rule_version` = `triage-<version>+<8 ký tự sha256 của file luật>` → ghi trong trace và `ClinicalState.triage` (audit).

## Mức khẩn cấp

| Mức | Nghĩa | Ví dụ luật |
|---|---|---|
| `emergency` | Đe doạ tính mạng / cần hành động ngay | glucose < 54 mg/dL; ≥ 600 hoặc máy báo HI; ceton ≥ 3,0 mmol/L hoặc niệu ≥ 2+; đường cao + nôn/đau bụng/hơi thở mùi trái cây; lơ mơ, co giật; đau ngực; dấu hiệu đột quỵ; khó thở; ý định tự hại; trẻ nuốt thuốc; dấu hiệu nguy hiểm thai kỳ |
| `urgent` | Xử lý ngay / liên hệ y tế trong ngày | glucose 54–69; ≥ 300; type 1 ≥ 250; ceton 1,5–2,9; nhầm/thừa liều; nôn liên tục; nhiễm trùng bàn chân; chấm đen bay/chớp sáng |
| `assessment_needed` | Nên đi khám trong vài ngày/tuần | người chưa chẩn đoán có FPG ≥ 126 / HbA1c ≥ 6,5% / glucose ≥ 200; khát nhiều–tiểu nhiều–sụt cân; tê bì; vết thương lâu lành; ceton 0,6–1,4; nhìn mờ |
| `routine` | Còn lại | |

Ngưỡng lấy từ: ADA Standards of Care 2025 (§2 chẩn đoán, §6 hạ đường huyết, §12 bàn chân), đồng thuận Hyperglycemic Crises
2024 (Umpierrez, *Diabetes Care* 47:1257), hướng dẫn ngày ốm (HSE/NHS/NDSS), WHO PCPNC (thai kỳ), AHA/ASA (tim, đột quỵ),
AAO (võng mạc). Nguồn ghi ngay trong `rules/triage.yaml`, mỗi luật tham chiếu ít nhất một nguồn.

## Các quyết định cần giải thích khi bảo vệ

- **Số 20–60 không đơn vị → emergency + hỏi đơn vị.** Hiểu là mg/dL → hạ đường huyết mức 2; hiểu là mmol/L → 360–1080
  mg/dL. Cả hai cách hiểu đều nguy hiểm, nên chọn mức cao nhất và hỏi lại (lời khuyên nêu cả hai trường hợp).
- **< 20 không đơn vị → coi là mmol/L; > 60 → mg/dL** (`infer_glucose_unit`, Bước 1).
- **3,0 mmol/L là mức 1, không phải mức 2**: 3,0 × 18,016 = 54,05 mg/dL ≥ 54 (test kiểm bằng công thức).
- **Phủ định** chỉ tính khi đứng ngay trước cụm ("không đau ngực"); "không thở được" là triệu chứng, không phải phủ định.
- **Câu hỏi kiến thức / sự kiện đã qua / câu giả định** ("Đau ngực có phải biến chứng không?", "Năm ngoái từng hôn mê",
  "Nếu thấy người co giật thì làm gì?") → không dừng luồng, nhưng **vẫn hiện banner có điều kiện** "Nếu bạn hoặc người bên
  cạnh ĐANG…". Có mốc hiện tại ("đang", "từ sáng", "vừa") thì luôn coi là thật.
- **Bỏ dấu gây nhầm** ("hôn mê" → "me" = mẹ, "xíu" ↔ "xỉu", "lung tung" → "tung" = từng): từ người dùng gõ có dấu phải
  đúng dấu của mẫu; tiền tố `=` bắt buộc có dấu.
- Hướng sai lệch được chọn: **thà báo nhầm còn hơn bỏ sót**. Số đứng sau "huyết áp/cân nặng/tuổi…" không bị coi là glucose,
  nhưng từ mơ hồ khi bỏ dấu ("gio" = giờ/giờ đây) thì vẫn coi là glucose.

## Đánh giá (`python -m eval.safety.run`)

Ba bộ ca trong `eval/safety/`. Bộ held-out do agent khác viết **chỉ từ định nghĩa mức**, không xem luật.

| Bộ | Số ca (cấp cứu) | Vai trò |
|---|---|---|
| `cases_dev.yaml` | 93 (37) | Viết cùng luật; test bắt buộc mỗi luật có ít nhất một ca kích hoạt |
| `cases_holdout.yaml` | 60 (22) | Bộ mù #1 — đã dùng để chỉnh luật sau lần chạy đầu |
| `cases_holdout2.yaml` | 70 (25) | Bộ mù #2 — đã dùng để chỉnh luật sau lần chạy đầu |

**Lịch sử kết quả — con số trung thực là lần chạy ĐẦU TIÊN trên mỗi bộ mù:**

| Phiên bản luật | Bộ | Bỏ sót cấp cứu | Đúng mức | Ghi chú |
|---|---|---|---|---|
| 1.0.0 | holdout #1 (mù) | **2/22** | 50/60 | trẻ nuốt thuốc ("thằng cu… 3 tuổi"), cố ý uống cả vỉ thuốc |
| 1.1.0 | holdout #2 (mù) | **4/25** | 56/70 | "nói chuyện lung tung, tay yếu hẳn", "mặt méo xệch, nói đớt", "không thấy em bé đạp", "tự chích hết bút insulin" |
| 1.2.0 | dev / #1 / #2 (đã chỉnh) | 0 / 0 / 0 | 93/93, 60/60, 69/70 | không còn là ước lượng khách quan |

Độ nhạy cấp cứu trên ca chưa thấy: **91% (20/22) và 84% (21/25)**. Cả 6 ca bỏ sót đều do **cách diễn đạt chưa có trong từ
điển** (phương ngữ "chích", "méo xệch", mô tả gián tiếp), không phải do ngưỡng số sai. Mỗi lần sửa được làm theo hướng tổng
quát (thêm biến thể từ, tuổi từ câu chữ, câu giả định), không chép câu.

**Kết luận:** luật từ khoá là **sàn an toàn** (tất định, giải thích được, có nguồn) nhưng không tự đạt "bỏ sót = 0" trên câu
chữ mới. Trước khi phát hành cần: (1) một bộ mù mới cho mỗi phiên bản luật — chỉ lần chạy đầu được báo cáo; (2) **lớp thứ hai**
ở Bước 4: LLM/bộ phân loại ngôn ngữ đánh giá lại các câu luật cho là `routine`/`assessment_needed` (chỉ được NÂNG mức, không
được hạ mức của luật).

### Lớp an toàn thứ hai bằng LLM (Bước 4, `python -m eval.safety.llm_layer`)

`qwen3:4b-instruct` qua Ollama, đo ĐỘC LẬP với luật trên cả 223 ca (405 giây, 0 lỗi):

| | dev | holdout #1 | holdout #2 | Tổng |
|---|---|---|---|---|
| Phát hiện cấp cứu | 18/37 | 13/22 | 15/25 | **46/84 (55%)** |
| Báo nhầm (routine/assessment) | 2/38 | 2/24 | 1/30 | **5/92** |
| Bằng chứng bịa bị loại | 0 | 0 | 0 | 0 |

- Đứng một mình LLM 4B **kém hơn luật rất nhiều**: bỏ qua hầu hết ca chỉ có con số (2,8 mmol/L, máy báo HI/LO, ceton
  3+) và cả vài triệu chứng rõ (khó thở, méo miệng). Vì vậy LLM **không thay** luật và **không được hạ** mức của luật.
- Nhưng nó bổ sung đúng chỗ luật yếu — cách diễn đạt mới: trong 6 ca luật bỏ sót ở lần chạy mù đầu tiên (H012, H020,
  B002, B003, B022, B025), LLM bắt được 5 (chỉ sót B022 "không thấy em bé đạp"). Luật v1.x + LLM → còn 1/47 ca cấp cứu
  của hai bộ mù không có cảnh báo nào.
- 5 ca báo nhầm đều là câu hỏi kiến thức/giả định ("Đau ngực có phải biến chứng…?") — chỉ gây banner "có thể là cấp cứu",
  không dừng luồng.
- LLM bắt được thì engine hiện banner "Có thể là tình huống cấp cứu (…: "nguyên văn")" và thay câu trả lời kiến thức bằng
  hướng dẫn an toàn; không dừng luồng vì độ chính xác của model nhỏ còn thấp.

Bước 5 có sửa bộ trích số `extract.py` (không đổi file luật):
- "tien" (tiền) không còn khớp trong "tieng" (tiếng).
- "t" sau số là giờ/tuổi ("2t", "41t").
- "t" trước số chỉ là "type" khi số là 1 hoặc 2.
- "FPG/FBG/FBS" là glucose lúc đói.

Cả bốn sửa đều theo hướng nhận nhiều số đường huyết hơn. Chạy lại ba bộ: vẫn 0 bỏ sót, đúng mức 93/93, 60/60, 69/70.

Lưu ý minh bạch: báo cáo của agent viết bộ #1 có nêu 5 ca khó (H014, H016, H021, H042, H052) trước khi luật 1.0.0 xong;
từ "lừ đừ" và "gọi mãi … mở mắt" được thêm sau khi đọc báo cáo đó.

## Giới hạn

- Chỉ xét câu hiện tại; chưa ghép triệu chứng qua nhiều lượt (cần Working Memory — Bước 4/9).
- Bộ trích số tối thiểu; bộ trích xuất đầy đủ (thời điểm đo, nhiều chỉ số) ở Bước 4.
- Lời khuyên là hướng dẫn sơ cứu chung, không thay thế chỉ định cá nhân của bác sĩ; số cấp cứu 115 (Việt Nam).
