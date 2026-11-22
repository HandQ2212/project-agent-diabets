# Knowledge Engine (Bước 6): RAG + Knowledge Graph

```
corpus.yaml (54 tài liệu, metadata) ──ingest──► chia đoạn (108) ──► embedding Ollama (bản có dấu + bản bỏ dấu)
                                                                    ├─► Postgres/pgvector  kb_<model>  (HNSW, cosine)
                                                                    └─► index/<model>.npz  (khi không có Postgres)
câu hỏi ──► BM25 (bỏ dấu, đồng nghĩa) ─┐
        └─► vector (pgvector/bộ nhớ) ──┴─► RRF ──► lọc nhóm bệnh nhân / chuyên khoa ──► gộp theo tài liệu ──► top-3
            ──► bỏ tài liệu dưới ngưỡng liên quan ──► ngữ cảnh cho LLM + số trong tài liệu được bộ kiểm số chấp nhận
```

| File | Vai trò |
|---|---|
| `corpus.yaml` (+ `corpus_*.yaml`) | Kho đã kiểm soát. Mỗi tài liệu có `specialty`, `audience` (nhóm theo `diabetes_status`), `version`, `valid_from`, `reviewer`, `source` |
| `corpus.py` | Nạp và kiểm tra metadata (thiếu trường, chuyên khoa hoặc nhóm lạ, trùng id → lỗi). Chia đoạn ≤ 550 ký tự, lặp lại 1 câu giữa hai đoạn. Nhãn kho `kb-<version>+<sha8>` |
| `search.py` | BM25, `OllamaEmbedder`, `MemoryStore`, `PgVectorStore`, `Retriever` (lai, RRF, lọc), `get_retriever()` |
| `ingest.py` | `python -m backend.clinical.knowledge.ingest [--model …]`: embedding rồi ghi pgvector và file chỉ mục |
| `graph.yaml`, `graph.py` | 48 thực thể, 53 quan hệ, mỗi quan hệ có tài liệu nguồn: nhận diện thực thể, truy vấn quan hệ |

**Nguồn kho.** Chuyển từ `knowledge/sources*.json` trên nhánh `develop` (do nhóm đồ án soạn: tóm tắt tiếng Việt của ADA,
NIDDK, CDC, WHO, Bộ Y tế QĐ 5481). Bỏ 4 đoạn:
- 3 đoạn dẫn nguồn thương mại có giấy phép không rõ (Vinmec, Long Châu).
- 1 đoạn mô tả mô hình cũ đã bỏ.

Trường `reviewer` ghi trung thực "chưa thẩm định chuyên môn". Nguồn và URL chỉ lưu nội bộ: không đưa vào prompt, không hiện
cho người dùng. Đoạn đã dùng được ghi vào `ClinicalState.evidence` (`<nhãn kho>:<id đoạn>`) để audit.

**Lọc.**
- `status`: chỉ lấy tài liệu dành cho nhóm bệnh nhân của người dùng. Ví dụ: người chưa mắc không nhận "mục tiêu HbA1c < 7%
  cho người đang điều trị".
- `specialties`: lọc theo chuyên khoa, dành cho các agent chuyên môn ở Bước 7.
- Composer dùng `status` khi đã biết trạng thái bệnh.

## Đánh giá (`python -m eval.knowledge.run --set dev|holdout`)

Chỉ số ở mức tài liệu. `recall@k` = trung bình |liên quan ∩ top-k| / |liên quan|. Mỗi câu có trung bình 2–4 tài liệu liên
quan (bản ADA/WHO và bản Bộ Y tế cùng chủ đề), nên recall@1 tối đa chỉ khoảng 0,3–0,5; `hit@k` và MRR dễ đọc hơn.

| Bộ | Câu | Ai viết |
|---|---|---|
| `questions_dev.yaml` | 50 trong + 10 ngoài phạm vi | Bộ câu hỏi cũ, viết CÙNG kho |
| `questions_holdout.yaml` | 70 trong + 10 ngoài phạm vi (15 câu có trạng thái bệnh) | Agent khác, chỉ đọc kho, không xem code truy xuất |

**Dev:** chọn cấu hình. Mọi số là sau khi thêm bản bỏ dấu.

| Cấu hình | recall@3 | recall@5 | hit@1 | hit@3 | MRR |
|---|---|---|---|---|---|
| BM25 | 0,698 | 0,796 | 0,72 | 0,94 | 0,84 |
| vector bge-m3 / qwen3-emb 0.6b / snowflake-arctic-embed2 | 0,799 / 0,748 / 0,812 | 0,865 / 0,831 / 0,874 | 0,92 / 0,88 / 0,94 | 0,92 / 0,94 / 0,98 | 0,93 / 0,92 / 0,96 |
| vector granite 278m / nomic (tiếng Anh) | 0,703 / 0,498 | 0,773 / 0,535 | 0,68 / 0,52 | 0,90 / 0,70 | 0,79 / 0,61 |
| lai BM25 + bge-m3 | 0,800 | 0,883 | 0,90 | 0,98 | 0,94 |
| lai BM25 + qwen3-emb | 0,807 | 0,862 | 0,96 | 0,98 | 0,97 |
| **lai BM25 + snowflake-arctic-embed2** (chọn) | 0,785 | 0,876 | 0,96 | 0,98 | 0,97 |

Quyết định trên dev:
- **Thêm bản bỏ dấu của mỗi đoạn.** Câu không dấu là nơi model embedding yếu nhất; lai + bge-m3 recall@5 tăng 0,836 → 0,883.
- **Chọn snowflake.** Xếp hạng ngang qwen3 nhưng tách câu ngoài phạm vi rõ nhất (cosine top-1 trong phạm vi ≥ 0,479; ngoài
  phạm vi ≤ 0,323). Ngưỡng liên quan đặt ở 0,40.
- **Không dùng.**
  - Chuẩn hoá viết tắt trước khi embedding: lẫn lộn, recall tăng nhưng hit@1 giảm.
  - KG làm danh sách xếp hạng thứ ba: MRR 0,97 → 0,92. Tài liệu nguồn của quan hệ thường không phải tài liệu trả lời.

**Bộ mù: lần chạy đầu, cấu hình đã chốt trước (con số báo cáo).**

| Cấu hình | recall@3 | recall@5 | hit@1 | hit@3 | MRR |
|---|---|---|---|---|---|
| BM25 | 0,671 | 0,769 | 0,73 | 0,90 | 0,82 |
| vector snowflake | 0,698 | 0,793 | 0,76 | 0,91 | 0,84 |
| **lai BM25 + snowflake** | **0,769** | **0,840** | **0,84** | **0,986** | **0,913** |
| lai + lọc nhóm bệnh nhân | 0,769 | 0,845 | 0,86 | 0,986 | 0,923 |
| lai BM25 + bge-m3 (so sánh) | 0,745 | 0,812 | 0,87 | 0,957 | 0,914 |

- Thứ tự giữ nguyên so với dev: lai > vector > BM25. Từ dev sang mù MRR giảm 0,97 → 0,91.
- Chỉ **1/70** câu không có tài liệu đúng trong top-3: "an do co chi so GI thap…", không dấu.
- Lọc nhóm bệnh nhân giúp nhẹ (MRR +0,01).
- **Ngưỡng 0,40 (chốt từ dev) trên bộ mù:** giữ 97% câu trong phạm vi nhưng chỉ chặn **6/10** câu ngoài phạm vi.
  - Lọt qua là câu sức khỏe khác (cảm cúm, đau dạ dày) và câu không dấu ("lich thi dau bong da", "cach doi mat khau wifi").
  - Nguyên nhân: bản bỏ dấu giúp xếp hạng, nhưng cũng làm câu không dấu bất kỳ "giống" kho hơn.
  - Câu ngoài phạm vi đã bị chặn trước đó ở bước hiểu ý định; ngưỡng này là lớp thứ hai. Kể cả khi lọt, prompt vẫn bảo LLM bỏ
    qua tài liệu không liên quan.

Bộ mù giờ đã được dùng. Lần chỉnh sau (ngưỡng, xử lý câu không dấu) cần bộ mù mới.

**Kho 1.1.0 (Bước 7):** thêm 12 tài liệu thuốc (`corpus_medications.yaml`).
- Chạy lại cùng cấu hình: dev MRR 0,957; bộ mù MRR 0,886 (trước đó 0,913), recall@5 0,830.
- Phần giảm chủ yếu là **nhãn chưa đủ**: bộ câu hỏi viết trước khi có tài liệu thuốc, nên câu về rượu bia và hạ đường huyết
  giờ lấy được `med-alcohol`, `med-hypoglycemia-by-class` (liên quan thật) nhưng không được tính.
- Bộ câu hỏi tri thức tiếp theo cần gán nhãn cả tài liệu thuốc.

## Giới hạn

- Kho nhỏ (54 tài liệu), chưa được bác sĩ thẩm định. Chưa có tài liệu về thuốc (Bước 7, Treatment Agent).
- Câu rất ngắn, không dấu, mơ hồ ("bi tieu duong an com dc ko") vẫn có thể lấy nhầm tài liệu.
- KG mới dùng để nhận diện thực thể và truy vấn quan hệ, chưa dùng để suy luận nhiều bước.
