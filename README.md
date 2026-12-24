# Project Diabetes

Trang web hỏi đáp về bệnh tiểu đường. Người dùng kể triệu chứng hoặc đưa chỉ số xét nghiệm, hệ thống giải thích như một bác sĩ nói chuyện với người bệnh: chỉ số đang ở mức nào, vì sao, nên làm gì tiếp. Mọi thứ chạy trên máy cá nhân, câu hỏi không gửi ra ngoài.

Đây là đồ án môn Phát triển hệ thống thông minh. Hệ thống không khám bệnh, không kê thuốc, và chưa được bác sĩ thẩm định.

![Trang hỏi đáp](bao_cao_project/hinh_anh/03_chat_va_truy_vet.png)

## Chạy

Cần Docker Desktop và [Ollama](https://ollama.com/download).

```sh
ollama pull qwen3:4b-instruct
ollama pull bge-m3
cp .env.example .env
```

Mở `.env`, đổi các mật khẩu mẫu, đặt `ADMIN_PASSWORD` cho trang quản lý, rồi:

```sh
docker compose up -d --build
```

Lần đầu Neo4j còn trống, cần nạp kho tri thức:

```sh
docker compose exec api python -m ml.seed_knowledge
docker compose exec api python -m ml.seed_graph
docker compose exec api python -m ml.ingest_pdf
```

Có hai trang, cổng đặt trong `.env`:

| Trang | Địa chỉ mặc định | Làm gì |
|---|---|---|
| Người dùng | http://localhost:8090 (`WEB_HOST_PORT`) | Hỏi đáp |
| Quản lý | http://localhost:8091 (`ADMIN_HOST_PORT`) | Thêm PDF, sửa đồ thị, thử tìm, thống kê, xem mô hình. Cần mật khẩu |

Muốn hệ thống biết thêm điều gì thì mở trang quản lý, thả một PDF vào. Các bước còn lại hệ thống tự làm.

Các lần sau chỉ cần `docker compose up -d`, dữ liệu vẫn còn. Lệnh cập nhật, sao lưu và cách xử lý khi có lỗi nằm ở [docs/4_VAN_HANH.md](docs/4_VAN_HANH.md).

## Hệ thống gồm gì

Một câu hỏi đi qua tối đa tám bước, mỗi bước do một Agent hoặc công cụ lo, LangGraph điều phối:

1. Kiểm tra an toàn: có dấu hiệu cấp cứu thì bảo gọi 115, hỏi liều thuốc thì từ chối.
2. Lập kế hoạch: đọc chỉ số trong câu hỏi, chọn công cụ.
3. Máy tính y khoa: BMI, đổi đơn vị, so chỉ số với ngưỡng.
4. Mô hình dự đoán: mạng nơ-ron học từ khảo sát NHANES, có gradient boosting làm ý kiến thứ hai.
5. Tìm tài liệu trong Neo4j bằng vector.
6. Tra đồ thị tri thức bằng Cypher.
7. Gợi ý chủ đề nên hỏi tiếp bằng DQN.
8. Viết câu trả lời bằng LLM, rồi bỏ câu nào có con số không khớp tài liệu.

## Đọc thêm

| Chủ đề | File |
|---|---|
| Các Agent, đường đi của câu hỏi, cách trả lời | [docs/1_HE_THONG.md](docs/1_HE_THONG.md) |
| Neo4j, đồ thị, file Cypher, thêm PDF | [docs/2_TRI_THUC.md](docs/2_TRI_THUC.md) |
| Dữ liệu huấn luyện, mô hình, kết quả | [docs/3_DU_LIEU_MO_HINH.md](docs/3_DU_LIEU_MO_HINH.md) |
| Docker, cập nhật, sao lưu, sự cố | [docs/4_VAN_HANH.md](docs/4_VAN_HANH.md) |
| Sổ tay bảo vệ đồ án | [docs/BAO_VE_DO_AN.md](docs/BAO_VE_DO_AN.md) |
| Báo cáo | [bao_cao_project](bao_cao_project/README.md) |

Kiểm thử: `docker compose exec api python -m pytest backend/tests -q` cho phần máy chủ, `npm test` trong `frontend/` cho phần web.
