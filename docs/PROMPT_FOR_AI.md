# Hướng dẫn và backlog cho AI tiếp nhận DCIS

> Cập nhật 23/11/2026, sau khi xong mọi bước của `REBUILD.md` (Bước 1–11).
> Tài liệu này chỉ liệt kê **những gì còn cần cải tiến**. Mọi con số bên dưới đã đối chiếu với code và artifact ở commit hiện tại.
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

## 3. Backlog còn lại

Thứ tự gợi ý: 5 (dọn dẹp, mở PR) → 1 → 2 → 3 → 4 → 6 → 7–9.

### Task 1 — Trang "Đánh giá nguy cơ" (luồng A, người chưa mắc)

**Hiện trạng.**
- Mô hình và `pick_risk_tool(inputs, context)` đã có trong `backend/clinical/predictive/risk.py`.
- `Prediction` (`base.py`) có `value`, `interval`, `confidence`, `explanations`, `model`, `version`.
- Nguy cơ hiện chỉ chạy qua chat. **Chưa có endpoint hay trang riêng.**

**Việc cần làm.**
1. **Backend: `POST /api/risk/evaluate`**, router mới `backend/app/risk.py`.
   - Nhận dict cùng định dạng `risk.py` đã dùng: chỉ số có đơn vị như `{'fpg': {'value': 5.9, 'unit': 'mmol/L'}}`; thiếu đơn
     vị → 422.
   - Gọi `pick_risk_tool`. Trả `Prediction` hoặc danh sách lỗi tiếng Việt của từng mô hình.
   - Giữ nguyên các luật từ chối có sẵn: ngưỡng chẩn đoán, đã mắc, thai kỳ, ngoài miền huấn luyện.
2. **Frontend: `pages/RiskAssessment.tsx`**, route `#/risk`, mục menu trong `main.tsx`.
   - **Chỉ hỏi các biến mô hình thật sự dùng:**
     - Bắt buộc: tuổi, giới, chiều cao + cân nặng (tự tính BMI), FPG kèm đơn vị.
     - Tuỳ chọn: HbA1c (có thì chọn mô hình 5 năm); huyết áp, mỡ máu, ALT (biến `full`).
   - **Tiền sử gia đình không phải biến của mô hình nào.** Nếu muốn hỏi thì chỉ dùng làm thông tin bổ sung trong lời khuyên,
     không đưa vào tính toán và không ghi là "đã tính".
   - **Kết quả:**
     - % nguy cơ kèm khoảng `interval`, mốc 3 hoặc 5 năm theo mô hình đã chọn.
     - Top 5 đóng góp SHAP, có dấu tăng/giảm, ghi rõ đơn vị là "đóng góp so với người trung bình".
     - Lời khuyên bước tiếp theo theo ADA.
   - **Không tự đặt ngưỡng "Thấp / Trung bình / Cao" theo trí nhớ.** Dùng ngưỡng có nguồn, hoặc so với tỉ lệ nền của dữ liệu
     huấn luyện.
   - Nhắc rõ "ước tính nguy cơ, không phải chẩn đoán", kèm cảnh báo dân số từ `model.json` (`population_warning`).
3. **Test.**
   - API: ca hợp lệ, thiếu đơn vị, FPG ≥ 126, HbA1c ≥ 6,5, đã mắc → đều đúng hành vi.
   - Frontend: chưa có thư viện test component. Hoặc tách logic (tính BMI, quy đổi đơn vị) ra hàm thuần và test bằng
     `node --test`, hoặc hỏi người dùng trước khi thêm Vitest/Testing Library.

### Task 2 — Tải file CGM lên (Libre / Dexcom)

**Hiện trạng.**
- `GET /api/patients/{id}/forecast` đã dự báo từ các lần đo nguồn `cgm` trong hồ sơ.
- Điều kiện dự báo: lịch sử liên tục **16 điểm 15 phút** (±3 phút; CGM 5 phút được lấy điểm gần mốc 15 phút), lần đo cuối
  ≤ 20 phút, giá trị 39,6–475,2 mg/dL.
- Trang Theo dõi đã có thẻ dự báo; hồ sơ demo có CGM giả lập.
- **Chưa có upload.**

**Việc cần làm.**
1. **`backend/clinical/tools/cgm.py`: parser.**
   - Định dạng cột của LibreView và Dexcom Clarity phải lấy từ **file xuất mẫu hoặc tài liệu chính thức**, không đoán.
   - Đơn vị phải đọc từ header; không rõ đơn vị → từ chối.
   - Xử lý múi giờ, dòng trùng, dòng sự kiện không phải glucose, giá trị "LO"/"HI".
2. **`POST /api/patients/{id}/cgm/upload`.**
   - Cần thêm `python-multipart` vào `requirements.txt` (hiện **chưa cài**).
   - Cần đồng ý `store_health_data`. Lưu `source='cgm'`, ghi audit, giới hạn kích thước file.
3. **Chỉ số CGM chuẩn.**
   - TIR 70–180, TBR < 70 và < 54, TAR > 180 và > 250, CV, GMI.
   - Ngưỡng và công thức GMI phải trích nguồn trong docstring và test: đồng thuận quốc tế về TIR (Battelino 2019), công thức
     GMI (Bergenstal 2018).
   - Ghi cảnh báo khi dữ liệu < 14 ngày hoặc < 70% thời gian có đo.
4. **Dự báo:** dùng `forecast.forecast()` có sẵn. **Không đổi thành "8 điểm"** — mô hình cần 16 điểm.
5. **Frontend:** nút "Tải lên dữ liệu CGM (.csv, .xlsx)" trên trang Theo dõi; biểu đồ 24 giờ có vùng 70–180; dự báo vẽ nét đứt
   kèm khoảng 80%.
6. **Test:** parser với file mẫu **tự tạo**, không dùng dữ liệu người thật, đặt trong `backend/tests/clinical/fixtures/`; chỉ
   số TIR/GMI tính tay từ công thức có nguồn.

### Task 3 — Loss bất đối xứng cho hạ đường huyết (CGM)

**Hiện trạng** (`ml/forecast/README.md`, test 17 bệnh nhân):
- LSTM RMSE 12,7 / 23,1 mg/dL ở 30 / 60 phút; ARIMA 13,6 / 25,3.
- Nếu chỉ báo khi "dự báo < 70": độ nhạy chỉ 0,15 ở 60 phút, vì MSE kéo dự báo về trung bình.
- Đang bù bằng ngưỡng báo động chọn trên val (< 90 ở 60 phút): độ nhạy 0,78 nhưng độ chính xác 0,16.
- Clarke vùng D 1,8%, so với 1,0% của ARIMA.

**Việc cần làm.**
1. Trong `ml/forecast/nets.py`, thêm loss:
   - L = w·(y − ŷ)² khi y < 70 và ŷ ≥ y; ngược lại (y − ŷ)².
   - Mạng dự báo **độ lệch so với giá trị cuối trên thang chuẩn hoá**, nên điều kiện phải tính trên mg/dL:
     y = last + Δ·std.
2. Thử w ∈ {2, 3, 5}.
   - **Chọn w trên val** theo tiêu chí ghi trước, ví dụ tối đa F2 của "dự báo < 70" với RMSE val không tăng quá 5%.
   - So sánh với 1.0.0 trên **cùng tập test**. Test đã được xem một lần, nên ghi rõ đây không còn là ước lượng mù.
3. **Báo cáo hai cách bắt hạ đường huyết:** "dự báo < 70" và ngưỡng báo động chọn trên val. Kèm Clarke/Parkes và KTC
   bootstrap theo bệnh nhân (`train.py` đã có sẵn).
4. Xuất `artifacts/glucose_forecast/1.1.0/`.
   - Đổi `MODEL_VERSION` trong `backend/clinical/predictive/forecast.py` **chỉ khi** kết quả val tốt hơn theo tiêu chí ở
     bước 2.
   - Cập nhật `eval.report`, đang đọc đường dẫn cố định 1.0.0.
5. **Hướng khác nên thử nếu loss chưa đủ:**
   - Bộ phân loại "sẽ < 70 trong 30/60 phút" riêng.
   - Thêm bữa ăn và insulin làm đầu vào; dữ liệu có ghi dạng văn bản.
   - Kiểm định ngoài trên bộ T1D 5 phút (BrisT1D, HUPA-UCM). **Hỏi trước khi tải.**

### Task 4 — Hiệu chỉnh mô hình Trung Quốc, nhóm FPG 110–125 mg/dL

**Hiện trạng** (`artifacts/t2d_risk_3y_cn/1.0.0/metrics.json` → `test_subgroups`), nhóm FPG 110–125 trên tập **test**:
- n = 1 249, 202 sự kiện.
- Dự đoán trung bình 17,2%, quan sát Kaplan–Meier 21,7% → E/O ≈ 0,79.
- C-index trong nhóm chỉ 0,654.

**Việc cần làm.**
1. **Không hiệu chỉnh trên tập test** — vấn đề được phát hiện trên chính tập này.
   - Khớp hiệu chỉnh trên dự đoán out-of-fold của train. `ml/risk/train.py` đã có CV 5-fold theo người.
   - Đánh giá trên test, và ghi rõ test đã dùng để phát hiện vấn đề.
2. Lựa chọn:
   - Hiệu chỉnh lại thang (Platt, hoặc nhân hệ số trên log-hazard) riêng cho nhóm FPG 110–125.
   - Hoặc isotonic trên xác suất 3 năm. Với survival thì phải hiệu chỉnh xác suất tại mốc 3 năm, có xử lý kiểm duyệt
     (dùng KM theo nhóm).
3. **Hiệu chỉnh đơn điệu trong nhóm không đổi thứ hạng trong nhóm**, nên C-index trong nhóm (0,654) sẽ không cải thiện.
   - C toàn bộ có thể đổi vì thứ hạng giữa các nhóm thay đổi; phải báo cáo C, E/O và Brier trước và sau.
   - Cần nói thẳng: hiệu chỉnh chỉ sửa **mức** nguy cơ, không sửa khả năng **phân biệt**.
4. Đóng gói hệ số vào `model.json` (phiên bản 1.1.0) và áp dụng trong `risk.py`. Có test cho cả nhóm được hiệu chỉnh lẫn
   nhóm không đổi.
5. **Liên quan:** mô hình 5 năm dự đoán thấp ở nhóm tuổi ≥ 60 (2,9% so với 5,5% quan sát). Nhưng nhóm này chỉ có 140 người,
   5 sự kiện — chưa đủ để hiệu chỉnh; chỉ ghi vào giới hạn.

### Task 5 — Dọn dẹp và mở PR

1. **`IMG_7908.jpeg`:** có toạ độ GPS trong EXIF, đang được git theo dõi dù đã có trong `.gitignore`.
   - Chạy `git rm --cached IMG_7908.jpeg` để bỏ khỏi các commit sau; **giữ file trên máy, không xoá ảnh của người dùng**.
   - Ảnh **đã nằm trong lịch sử git trên GitHub ở mọi nhánh**, nên muốn gỡ hẳn phải viết lại lịch sử
     (`git filter-repo`) rồi force-push. Việc này ảnh hưởng cả nhóm: **hỏi người dùng trước**.
2. **Ruff:** `ruff check backend ml` báo 2 lỗi E741 (biến tên `l`), ở `backend/clinical/predictive/trees.py:46` và
   `ml/risk/models.py:112`. `--select F` đã sạch.
3. **Báo cáo phát hành:**
   - Chạy `python -m eval.report > RELEASE_REPORT.md`.
   - Bổ sung phần cần LLM bằng kết quả đã ghi trong `eval/README.md`; không chạy lại bộ mù rồi báo như lần đầu.
4. **PR** `feature/dcis-rebuild` → `develop`.
   - Mô tả tóm tắt Bước 1–11 và giới hạn đã biết (mục 4).
   - Cần xác nhận của người dùng trước khi mở, vì đây là thao tác công khai.

### Task 6 — Bộ đánh giá mù mới

- Mọi bộ mù đã được chạy hoặc dùng để chỉnh, gồm: Safety Gate ×2, phỏng vấn, tri thức, liều thuốc ×2, Verifier, đầu-cuối
  72 ca.
- Trước lần chỉnh lớn tiếp theo: nhờ agent khác viết bộ mới **chỉ từ định nghĩa**, không đọc code.
- Chốt cấu hình trên dev, rồi chạy một lần và báo cáo.

### Task 7 — Hồ sơ người dùng: xác thực và phân quyền

- Hiện không có đăng nhập: id hồ sơ là UUID lưu trong `localStorage`, nên **ai có id đều đọc được**. Chỉ phù hợp demo.
- Nếu demo trước người ngoài:
  - Thêm xác thực (phiên hoặc token), ràng buộc hồ sơ với tài khoản.
  - Giới hạn tốc độ cho `/api/patients`.
  - Giữ audit hiện có.

### Task 8 — Chất lượng các lớp LLM (số liệu lần chạy mù đầu)

| Phần | Hiện trạng | Hướng cải thiện |
|---|---|---|
| Định tuyến agent | top-1 0,571 | Nhãn rõ hơn, thêm từ khoá/thực thể KG, hoặc cho LLM chọn agent kèm luật kiểm |
| RAG ngoài phạm vi | từ chối đúng 60% ở ngưỡng 0,40 | Hiệu chỉnh ngưỡng trên dev; bộ phân loại "trong phạm vi" riêng |
| Nhận diện yêu cầu liều | luật OR LLM: nhạy 1,00, báo nhầm 0,37 | Giảm báo nhầm mà giữ độ nhạy 1,00; câu thông tin thuốc không nên bị từ chối |
| Verifier | luật OR LLM: phát hiện 0,973, báo nhầm 0,156 | Giảm báo nhầm, vì câu đúng bị bỏ làm câu trả lời cụt |
| Hai ca tranh luận (E027, E066) | giữ hành vi | Hỏi người dùng nên chốt hành vi nào, rồi thêm vào bộ dev |

### Task 9 — Nối dữ liệu theo dõi vào trò chuyện

- Data Agent hiện chỉ dùng tóm tắt 14 ngày SMBG.
- Chưa dùng chỉ số CGM (TIR…) hay kết quả dự báo trong chat.
- Chưa truy vấn được lịch sử thuốc/bữa ăn.
- Khi thêm phải giữ cả hai điều kiện: đồng ý `use_in_chat`, và luật "dự báo chỉ để nhắc đo lại".

---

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
Đọc `docs/PROMPT_FOR_AI.md`, `docs/HANDOFF.md` và `eval/README.md` trước khi sửa code.

Hôm nay làm: [TASK ... — tên task].
Yêu cầu:
1. Tuân thủ mục 1.3 (ranh giới y khoa); giá trị tham chiếu y khoa phải có nguồn.
2. Không làm gãy test hiện có (`python -m pytest ml/tests backend/tests -q`) và `python -m eval.report`.
3. Commit nhỏ kèm test; hỏi tôi trước khi tải dữ liệu/model, push, mở PR hay viết lại lịch sử git.
```
