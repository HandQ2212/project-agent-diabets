# Hướng dẫn và backlog cho AI tiếp nhận DCIS

> Cập nhật 23/11/2026, sau khi xong mọi bước của `REBUILD.md` (Bước 1–11).
> Tài liệu này là bối cảnh chung; việc cụ thể nằm trong các thẻ ở `docs/tasks/`. Mọi con số bên dưới đã đối chiếu với code và artifact ở commit hiện tại.
> Đọc kèm `docs/HANDOFF.md` (trạng thái, quyết định đã chốt) và `eval/README.md` (mọi bộ đánh giá).

---

## 1. Bối cảnh

### 1.1. Kiến trúc (đã có)

1. **Suy luận (LLM).**
   - Ollama cục bộ `qwen3:4b-instruct`.
   - LangGraph 3 nút: `extract` → `understand` → `orchestrate`, bọc ngoài bởi `SafetyGateEngine`.
   - Agent chuyên môn (Diagnosis, Treatment, Lifestyle, Complication, Data) là **vai trò logic** ghép vào một lời gọi LLM, không
     phải nhiều model.
2. **Dự đoán (ML/DL).** Huấn luyện offline trong `ml/`, backend chỉ nạp JSON và chạy bằng numpy.
   - `t2d_risk_3y_cn`: Trung Quốc, 3 năm.
     - Biến `core`: tuổi, giới, BMI, FPG.
     - Biến `full`: thêm huyết áp tâm thu/tâm trương, cholesterol toàn phần, triglycerid, ALT.
   - `t2d_risk_5y`: NAGALA (Nhật), 5 năm.
     - Biến `core`: thêm HbA1c.
     - Biến `full`: thêm vòng eo, mỡ máu, men gan, rượu, thuốc lá, vận động…
   - Cả hai đều là survival XGBoost (`survival:cox`), chọn so với Cox PH theo IPA. Giải thích bằng TreeSHAP; đóng góp tính
     trên thang log-hazard.
   - `glucose_forecast` 1.0.0: LSTM, dự báo CGM 30/60 phút từ **16 điểm × 15 phút (4 giờ)**, bộ ShanghaiT1DM/T2DM.
   - Isolation Forest theo từng người cho lần đo SMBG.
3. **Tri thức và luật.**
   - RAG lai: BM25 + pgvector + RRF, đồ thị tri thức nhẹ chỉ dùng để liên kết thực thể. **66 tài liệu**, corpus 1.1.0.
   - Safety Gate: **32 luật** trong `backend/clinical/safety/rules/triage.yaml`, kèm lớp LLM chỉ được nâng mức khẩn cấp.
   - Công cụ tất định trong `backend/clinical/tools/`.

### 1.2. Môi trường

- **Nhánh:** `feature/dcis-rebuild`, đã push lên origin, **chưa có PR**. Commit nhỏ, kèm test.
- **Python:** 3.15.2 (`.venv`).
  - `pandas.read_excel` segfault trên 3.15 khi chuyển cột thời gian → đọc Excel bằng openpyxl/xlrd (xem
    `ml/forecast/data.py`).
  - xgboost và torch trong cùng tiến trình segfault do OpenMP → test torch đặt `torch.set_num_threads(1)`.
- **Postgres 16 + pgvector:** `docker compose up -d db`, cổng 5433.
- **Ollama** chạy trên máy.
- **Frontend:** React 18, Vite 6, TypeScript, hash router, sáng/tối. Test frontend hiện chỉ là `node --test`
  (`frontend/tests/stream.test.ts`); chưa có thư viện test component.
- **Dữ liệu thô** trong `data/raw/` (gitignore). **Hỏi người dùng trước khi tải** dataset hoặc model mới.

### 1.3. Ranh giới y khoa (bắt buộc)

1. **Cấp cứu:** Safety Gate chạy trước, theo luật tất định.
   - Cấp cứu rõ → banner đỏ và dừng, không chờ LLM.
   - Câu hỏi chung hoặc sự kiện đã qua → banner có điều kiện, không dừng luồng (quyết định 22/11).
   - Bỏ sót cấp cứu là **lỗi chặn release**.
2. **Thuốc:** chỉ giải thích cơ chế, tác dụng phụ, tương tác. Không kê đơn, không đổi/ngừng thuốc, không nói số đơn vị/mg cần
   dùng. Có ba lớp chặn: luật `dose_request`, LLM, bộ kiểm số đầu ra.
3. **Dự đoán ≠ chẩn đoán:**
   - Mô hình nguy cơ chỉ chạy cho người **chưa mắc**.
   - FPG ≥ 126 mg/dL hoặc HbA1c ≥ 6,5% → không chạy, khuyên xét nghiệm xác nhận.
   - Dự báo CGM chỉ cho người đã chẩn đoán típ 1/2, không mang thai.
4. **Trích dẫn:** không hiện nguồn thô trong câu trả lời; nguồn lưu trong `trace` và audit.
5. **LLM không tính toán:** số và đơn vị chỉ đến từ parser tất định và `backend/clinical/tools/`. LLM không bao giờ đoán đơn
   vị.
6. **Giá trị tham chiếu y khoa trong code và test phải lấy từ công thức hoặc nguồn có trích dẫn**, không viết theo trí nhớ
   (dự án đã từng sai 3 test vì vậy).
7. **Dữ liệu người bệnh chỉ là demo/giả lập.**

---

## 2. Lệnh kiểm chứng

```bash
.venv/bin/python -m pytest ml/tests backend/tests -q
```

```bash
.venv/bin/python -m eval.report
```

```bash
cd frontend && npm test && npm run build
```

- `pytest`: hiện có 310 test.
- `eval.report`: tất định, vài giây; thoát mã 1 nếu Safety Gate bỏ sót cấp cứu.
- Bộ đầu-cuối cần LLM thật, mất 10–40 phút: `python -m eval.clinical.run --set holdout --repeat 2`.

**Quy trình bộ mù** (`eval/README.md`):
- Bộ mù do agent khác viết, không đọc code.
- Chốt cấu hình trên bộ dev trước, chỉ báo cáo lần chạy đầu.
- **Mọi bộ mù hiện có đều đã dùng.** Lần chỉnh tiếp theo cần bộ mới (xem Task 6).

---

## 3. Backlog — đã tách thành thẻ task

Mỗi việc là một thẻ tự đủ trong [docs/tasks/](tasks/README.md). Mỗi thẻ ghi:
- hiện trạng đã đối chiếu code;
- file **được sửa** và **không được sửa**;
- đặc tả, tiêu chí hoàn thành;
- những việc phải hỏi người dùng.

Giao cho agent: đưa đường dẫn thẻ kèm câu mẫu ở mục 5. **Mỗi agent một thẻ, một nhánh `task/<ID>-...`.**

| ID | Việc | Phụ thuộc |
|---|---|---|
| T01 | Dọn lint, bỏ ảnh GPS khỏi git, sinh báo cáo phát hành | — |
| T02 | API `POST /api/risk/evaluate` | — |
| T03 | Trang "Đánh giá nguy cơ" | T02 |
| T04 | Parser file CGM (LibreView, Dexcom Clarity) | — |
| T05 | API tải CGM + chỉ số + dự báo | T04 |
| T06 | Giao diện tải CGM + biểu đồ 24 giờ | T05 |
| T07 | Loss bất đối xứng cho hạ đường huyết, `glucose_forecast` 1.1.0 | — |
| T08 | Hiệu chỉnh mô hình Trung Quốc, nhóm FPG 110–125 | — |
| T09 | Bộ đánh giá mù mới (agent **không đọc code**) | — |
| T10 | Xác thực và phân quyền hồ sơ | T05, T06 |
| T11 | Định tuyến agent, RAG ngoài phạm vi, báo nhầm liều/Verifier | T09 |
| T12 | Đưa chỉ số CGM và dự báo vào trò chuyện | T05, T07 |

- **Đợt song song an toàn:** đợt 1 gồm T01, T02, T04, T07, T08, T09. Bảng file xung đột nằm trong `docs/tasks/README.md`.
- **Người điều phối** (không giao cho agent): merge các nhánh, cập nhật `docs/HANDOFF.md` và `eval/README.md`, nối bộ mù của
  T09 vào `run.py`, push, mở PR `feature/dcis-rebuild` → `develop`. **Mọi bước push và PR cần người dùng đồng ý.**

## 4. Giới hạn đã biết (nói rõ khi bảo vệ)

- **Mô hình Trung Quốc:** C 0,923 toàn bộ, nhưng trong từng nhóm FPG chỉ 0,65–0,83. Phần lớn khả năng xếp hạng đến từ chính
  FPG.
- **Dự báo CGM:**
  - Một trung tâm, chủ yếu T2DM; test chỉ có 2 người T1DM.
  - Lấy mẫu 15 phút; không dùng bữa ăn/insulin.
  - Cảnh báo hạ đường huyết nhiều báo nhầm.
- **Isolation Forest** chỉ được đánh giá trên chuỗi giả lập do nhóm tự thiết kế.
- **Drift theo thời gian** chưa đo được vì chưa có dữ liệu triển khai.

---

## 5. Câu giao việc mẫu cho phiên AI mới

```markdown
Tôi đang làm đồ án DCIS (Diabetes Clinical Intelligence System), nhánh `feature/dcis-rebuild`.

Đọc `docs/PROMPT_FOR_AI.md` (mục 1–2) rồi làm đúng thẻ `docs/tasks/T<ID>-....md`.
Yêu cầu:
1. Tuân thủ mục 1.3 (ranh giới y khoa); giá trị tham chiếu y khoa phải có nguồn.
2. Làm trên nhánh `task/T<ID>-...` tách từ `feature/dcis-rebuild`; chỉ sửa file trong mục "Được sửa" của thẻ.
3. Đạt mọi tiêu chí hoàn thành của thẻ; không làm gãy `python -m pytest ml/tests backend/tests -q` và `python -m eval.report`.
4. Hỏi tôi trước khi tải dữ liệu/model, cài thư viện, push, mở PR hay viết lại lịch sử git.
5. Xong thì báo cáo theo mục "Báo cáo khi xong" trong docs/tasks/README.md.
```
