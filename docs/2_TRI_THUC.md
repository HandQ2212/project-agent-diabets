# Kho tri thức

Toàn bộ tri thức nằm trong một cơ sở dữ liệu Neo4j. Neo4j vừa giữ đoạn tài liệu kèm vector để tìm theo nghĩa, vừa giữ đồ thị các khái niệm để tra quan hệ, nên không cần thêm cơ sở dữ liệu vector riêng.

## Có gì bên trong

| Loại node | Số lượng | Là gì |
|---|---|---|
| Document | 448 | Đoạn tài liệu: 197 đoạn từ PDF hướng dẫn của Bộ Y tế, 61 đoạn tóm tắt viết tay, 190 đoạn lấy tự động từ web CDC và NIDDK |
| Entity | 91 | Khái niệm: bệnh, triệu chứng, xét nghiệm, yếu tố nguy cơ, biến chứng, cách phòng, nhóm thuốc |
| Topic | 80 | Chủ đề của các đoạn |
| WebSource | 25 | Trang web gốc |

Tổng cộng 644 node, 958 quan hệ, trong đó 132 quan hệ y khoa giữa các khái niệm thuộc 17 loại, ví dụ `HAS_SYMPTOM`, `INCREASES_RISK_OF`, `DIAGNOSES`, `CAN_CAUSE`, `MONITORED_BY`. Mỗi quan hệ đều trỏ về đoạn tài liệu làm căn cứ.

190 đoạn lấy tự động từ web chưa ai đọc duyệt, nên không bao giờ được dùng để viết câu trả lời. Kho không chứa liều thuốc.

## Tài liệu lấy từ đâu

Hướng dẫn chẩn đoán và điều trị đái tháo đường típ 2 của Bộ Y tế (QĐ 5481/QĐ-BYT, 2020), Standards of Care 2026 của Hiệp hội Đái tháo đường Hoa Kỳ, và các trang của WHO, CDC, NIDDK. Các đoạn viết tay đã được so từng con số với bản gốc. Chưa có bác sĩ nào thẩm định, khi trình bày phải nói rõ điều này.

Hai hướng dẫn khác nhau ở vài chỗ, mỗi bên được giữ thành một đoạn riêng:

| | Bộ Y tế | ADA 2026 |
|---|---|---|
| Tuổi bắt đầu tầm soát | 45 | 35 |
| Huyết áp mục tiêu | dưới 140/90, dưới 130/80 nếu có biến chứng thận hoặc nguy cơ tim mạch cao | dưới 130/80 |

## Tìm tài liệu cho một câu hỏi

1. Câu gõ không dấu được khôi phục dấu trước.
2. bge-m3 biến câu hỏi thành vector 1024 chiều.
3. Neo4j tính độ giống với từng đoạn, giữ tối đa 3 đoạn từ 0,53 trở lên (đoạn PDF từ 0,60).
4. Đoạn viết riêng cho thai phụ, người cao tuổi hoặc người nằm viện bị bỏ nếu người hỏi không thuộc nhóm đó.
5. Tìm được ít nhất một đoạn thì mới tra tiếp đồ thị: nhận ra khái niệm trong câu hỏi, lấy tối đa 10 quan hệ và 2 tài liệu mà các quan hệ đó dẫn tới.

bge-m3 được chọn sau khi so với bốn mô hình khác trên cùng bộ câu hỏi tiếng Việt: tìm đúng trong 3 đoạn đầu ở 95% câu, mô hình dùng trước đó chỉ 59%. Ngưỡng 0,53 nằm giữa câu trong chủ đề thấp nhất (0,567) và câu ngoài chủ đề cao nhất trong bộ đo (0,501). Ngưỡng này không tuyệt đối: câu "Giá xe máy Honda có làm tăng đường huyết không?" đạt 0,561 và vẫn lọt.

Tìm theo vector dùng Cypher:

```cypher
MATCH (d:Document)-[:ABOUT]->(t:Topic)
WHERE d.embedding IS NOT NULL
WITH d, t, 2 * vector.similarity.cosine(d.embedding, $vector) - 1 AS score
RETURN d.title, d.text, score ORDER BY score DESC LIMIT 3
```

## Xem đồ thị

Mở http://localhost:7474, đăng nhập bằng `NEO4J_USER` và `NEO4J_PASSWORD` trong `.env`.

Toàn bộ khái niệm và quan hệ:

```cypher
MATCH (a:Entity)-[r]->(b:Entity) RETURN a, r, b
```

Mọi thứ liên quan tới HbA1c:

```cypher
MATCH p=(:Entity {id:'hba1c'})-[]->() RETURN p
```

Đi nhiều bước, từ béo bụng tới bệnh, tới biến chứng, tới xét nghiệm cần theo dõi:

```cypher
MATCH (:Entity {id:'beo-bung'})-[:INCREASES_RISK_OF]->()-[:IS_A]->(:Entity {id:'dtd'})
      -[:CAN_CAUSE]->(c:Complication)-[:MONITORED_BY]->(t:Test)
RETURN c.name, collect(t.name)
```

## File Cypher

`knowledge/knowledge_graph.cypher` là bản xuất toàn bộ Neo4j, gồm cả vector. Nạp vào một Neo4j trống mất khoảng 47 giây và ra đúng 644 node, 958 quan hệ:

```sh
cypher-shell -u neo4j -p <mật khẩu> -f knowledge_graph.cypher
```

Xuất lại sau khi sửa kho:

```sh
docker compose exec api python -m ml.export_graph --out knowledge/knowledge_graph.cypher
```

## Thêm tri thức ở trang quản lý

Mở trang quản lý, mục Tri thức, thả PDF vào khung. Hệ thống tự chạy sáu bước và hiện tiến độ từng bước:

| Bước | Làm gì | Vì sao | Code |
|---|---|---|---|
| 1. Nhận file | Kiểm tra đúng là PDF, chưa có trong kho | Nạp trùng thì câu trả lời lặp một nguồn | `backend/app/admin.py`, `library.py` |
| 2. Đọc chữ | Lấy chữ từng trang, giữ bố cục | Chỉ tìm được trong chữ, không tìm được trong ảnh | `ml/add_knowledge.py` |
| 3. Chia đoạn | Cắt theo mục, tối đa 1.000 ký tự | Mỗi câu hỏi chỉ cần vài đoạn, không cần cả cuốn | `ml/ingest_pdf.py` |
| 4. Tạo vector | bge-m3 đổi mỗi đoạn thành 1.024 số | Đoạn gần nghĩa thì dãy số gần nhau | `backend/app/rag.py` |
| 5. Ghi vào Neo4j | Lưu đoạn, nối `ABOUT` tới chủ đề và `MENTIONS` tới khái niệm được nhắc | Ghi trong một giao dịch nên không có tài liệu nạp dở | `ml/add_knowledge.py` |
| 6. Cập nhật file Cypher | Xuất lại toàn bộ kho | Để sao lưu và nạp sang máy khác | `ml/export_graph.py` |

PDF 16 trang (42 đoạn) mất chưa tới 10 giây. Xong bước 5 là trang hỏi đáp dùng được ngay, không phải khởi động lại. Muốn biết tài liệu mới đã được dùng chưa thì vào mục Thử tìm.

Những điều cần biết:

- Hệ thống từ chối PDF chụp ảnh (không có chữ), PDF có mật khẩu, file trên 50 MB và tài liệu không nhắc gì tới đái tháo đường.
- Thêm lại file cùng tên thì bản mới thay bản cũ. Thêm lại đúng file cũ thì hệ thống báo đã có.
- PDF mới làm kho có thêm đoạn để đọc, không tự sinh quan hệ y khoa. Quan hệ thì thêm bằng tay ở mục Đồ thị, vì để máy tự rút quan hệ y khoa mà không ai duyệt thì dễ sai.
- Người thêm chịu trách nhiệm về nội dung. Hệ thống trả lời theo tài liệu được đưa vào, không biết tài liệu đúng hay sai.
- Bộ gốc chỉ xem được. Tạm tắt và xoá chỉ áp dụng cho phần tự thêm.

File PDF đã thêm nằm ở `data/raw/them/`, sổ ghi ở `data/raw/them/library.json`.

## Sửa bộ gốc

Bộ gốc sửa bằng file để mọi thay đổi đều có trong Git.

| Muốn sửa | Sửa file | Chạy |
|---|---|---|
| Đoạn tóm tắt | `knowledge/sources.json`, `sources_v2.json` | `python -m ml.seed_knowledge` |
| Khái niệm, quan hệ | `knowledge/graph_entities.json` | `python -m ml.seed_graph` |
| Câu soạn sẵn cho con số hay hỏi | `knowledge/key_facts.json` | build lại `api`; `test_key_facts.py` kiểm từng con số có trong tài liệu |
| PDF gốc của Bộ Y tế | `knowledge/pdf_sources.json` | `python -m ml.ingest_pdf` |
| Trang web | `knowledge/web_sources.json` | `python -m ml.refresh_web` |

Lệnh `python` chạy trong container: thêm `docker compose exec api` ở đầu. Xong thì `docker compose restart api`.
