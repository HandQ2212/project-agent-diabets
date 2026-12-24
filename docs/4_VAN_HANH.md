# Vận hành

## Các dịch vụ

| Dịch vụ | Địa chỉ trên máy | Việc |
|---|---|---|
| web | http://localhost:8090 (đặt bằng `WEB_HOST_PORT`) | Trang người dùng: hỏi đáp |
| admin | http://localhost:8091 (đặt bằng `ADMIN_HOST_PORT`) | Trang quản lý, cần mật khẩu `ADMIN_PASSWORD` |
| api | http://localhost:8001 (đặt bằng `API_HOST_PORT`) | FastAPI, các Agent |
| neo4j | http://localhost:7474 | Kho tri thức |
| mysql | chỉ trong mạng Docker | Số lượt hỏi theo ngày cho trang Thống kê, không có nội dung. Tắt bằng `USAGE_STATS=false` |
| Ollama | http://localhost:11434 | LLM và embedding, chạy ngoài Docker để dùng GPU của máy |

Cả năm container tự chạy lại khi mở Docker Desktop. Xem trạng thái, cả năm phải ghi `healthy`:

```sh
docker compose ps
```

## Việc hay làm

Chạy lại sau khi sửa code:

```sh
docker compose up -d --build
```

Vừa sửa vừa xem, API tự nạp lại khi lưu file:

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
```

Xem log của API:

```sh
docker compose logs -f api
```

Đổi mật khẩu trang quản lý: sửa dòng `ADMIN_PASSWORD` trong `.env`, chạy lệnh dưới. Mọi phiên đang đăng nhập hết hạn theo.

```sh
docker compose up -d
```

Dừng, dữ liệu vẫn còn (đừng thêm `-v`, cờ đó xoá luôn Neo4j):

```sh
docker compose down
```

## Kiểm thử

```sh
docker compose exec api python -m pytest backend/tests -q
```

Phần web, chạy trong `frontend/`:

```sh
npm test
```

Đo câu trả lời thật bằng 26 câu hỏi có đáp án, mất khoảng 2 phút mỗi vòng:

```sh
python -m ml.run_answer_regression --runs 3 --base-url http://localhost:8001 --out artifacts/agent_eval/answer_regression
```

Bộ câu này kiểm ba điều: con số có đúng không, có nói nhầm sang nhóm khác không, và câu trả lời có lộ nguồn không.

Bộ 26 câu chấm tự động nên bỏ sót lỗi mà nó không biết trước. Vì vậy có thêm bộ câu viết như người dùng thật (gõ không dấu, viết tắt, hỏi hai lượt), không có luật chấm, phải đọc bằng mắt:

```sh
python -m ml.run_answer_holdout tim_loi --out artifacts/agent_eval/cau_hoi_moi_sau.json
```

`tim_loi` là 40 câu dùng để tìm và sửa lỗi. `niem_phong` là 15 câu chỉ chạy một lần sau khi sửa xong, để biết câu lạ thì hệ thống trả lời thế nào. Đã chạy rồi thì muốn đo tiếp phải viết câu mới. Kết quả và cách chấm: [cau_hoi_moi_cham_diem.md](../artifacts/agent_eval/cau_hoi_moi_cham_diem.md).

## Sao lưu Neo4j

Bản sao nhanh nhất là file Cypher: bấm "Tải file Cypher" ở trang quản lý, hoặc xuất bằng lệnh ở [2_TRI_THUC.md](2_TRI_THUC.md). File PDF gốc đã thêm thì nằm riêng ở `data/raw/them/`, cần chép thêm. Muốn sao cả ổ dữ liệu:

```sh
docker compose stop neo4j
docker run --rm -v project_neo4j_data:/data -v "$PWD":/backup alpine tar czf /backup/neo4j_data.tgz -C /data .
docker compose start neo4j
```

## Mở ra internet

Tên miền `diabetes.handq2212.site` đi qua Cloudflare Tunnel, bình thường để tắt. Chỉ trang người dùng được mở, ai cũng vào được. Trang quản lý không đi qua đường này. Bật:

```sh
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml up -d tunnel
```

Tắt:

```sh
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml stop tunnel
```

Khoá trong `.cloudflared/` và file `.env` là bí mật, đã được Git bỏ qua.

## Khi có lỗi

| Thấy gì | Thường do | Cách xử lý |
|---|---|---|
| Web báo mô hình ngôn ngữ chưa chạy | Ollama tắt | Mở Ollama, tải lại trang |
| Cổng 8090 bị chiếm | Chương trình khác đang dùng | Đổi `WEB_HOST_PORT` trong `.env`, chạy `docker compose up -d` |
| Câu nào cũng nói ngoài phần nắm chắc | Neo4j trống hoặc nạp bằng mô hình embedding khác | Chạy lại ba lệnh nạp trong README |
| Nạp PDF báo không thấy file | File trong `data/raw/pdf` là đường tắt trỏ ra ngoài | Chép file thật vào, rồi `docker compose restart api` |
| Trang quản lý báo đang khoá | `ADMIN_PASSWORD` trống | Đặt mật khẩu trong `.env`, chạy `docker compose up -d` |
| Thêm PDF báo không có chữ | PDF là ảnh chụp | Chuyển sang PDF có chữ (OCR) rồi thêm lại |
| Trả lời rất chậm | Máy đang nặng, Ollama phải đổi qua lại giữa hai mô hình | Đóng bớt ứng dụng, hỏi từng câu |
