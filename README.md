# DCIS — Diabetes Clinical Intelligence System

Trợ lý AI chuyên về đái tháo đường theo kiến trúc hybrid: LLM + agent để suy luận và hỏi thêm, mô hình ML/DL
tự huấn luyện để dự đoán nguy cơ và phân tích xu hướng, tri thức + luật y khoa để kiểm soát an toàn. **Không phải bác sĩ, không kê đơn, không thay đổi điều trị.**

> **Trạng thái nhánh `feature/dcis-rebuild`:** hạ tầng web chạy được; phần AI đang được xây lại từ đầu.
> Chat hiện trả lời bằng engine giả lập. Xem [REBUILD.md](REBUILD.md) (đã giữ/bỏ gì, giao thức, lộ trình) và thiết kế:
> [agent](docs/design/01_AGENT_DCIS.md), [ML/DL](docs/design/02_ML_DL.md).

Không nhập dữ liệu sức khỏe thật hoặc thông tin nhận dạng cá nhân.

## Chạy nhanh

```sh
cp .env.example .env
docker compose up --build -d
```

- Web: <http://localhost:8080>
- API docs: <http://localhost:8001/docs>

Phát triển không dùng Docker:

```sh
pip install -r requirements.txt
uvicorn backend.app.main:app --reload --port 8000
cd frontend && npm ci && npm run dev   # http://localhost:5173
```

## Kiểm thử

```sh
python -m pytest backend/tests -q
cd frontend && npm test && npm run build
```

## Cloudflare Tunnel

Khóa và cấu hình trong `.cloudflared/` là bí mật, không đưa lên Git.

```sh
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.tunnel.yml down
```

Phiên bản trước (RAG + Neo4j + mô hình phân loại + RL, báo cáo đồ án) nằm trên nhánh `develop`.
