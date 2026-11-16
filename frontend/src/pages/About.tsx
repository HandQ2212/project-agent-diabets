import type { HealthStatus } from '../types';

const PARTS: [string, string][] = [
  ['Safety Gate', 'Phát hiện tình huống cấp cứu và dừng luồng ngay.'],
  ['Clinical Orchestrator', 'Điều phối suy luận, xác định thông tin còn thiếu.'],
  ['Clinical Interview', 'Hỏi thêm những câu thật sự làm thay đổi đánh giá.'],
  ['Agent chuyên môn', 'Chẩn đoán, điều trị, lối sống, biến chứng — kích hoạt khi cần.'],
  ['Clinical Verifier', 'Kiểm tra kết luận thiếu căn cứ hoặc khuyến nghị nguy hiểm.'],
  ['Patient Memory', 'Ghi nhớ hồ sơ có sự đồng ý, phân biệt dữ kiện và giả thuyết.'],
  ['Knowledge Engine', 'Kho tri thức kiểm duyệt, đồ thị tri thức và luật y khoa.'],
  ['Mô hình dự đoán (ML)', 'Ước tính nguy cơ mắc đái tháo đường type 2, phát hiện bất thường — agent gọi như công cụ.'],
  ['Dự báo đường huyết (DL)', 'LSTM/TCN dự báo 30–60 phút từ dữ liệu CGM, ưu tiên phát hiện hạ đường huyết.'],
];

export function About({ health }: { health: HealthStatus | null }) {
  return (
    <section className="page">
      <p className="eyebrow">Giới thiệu</p>
      <h1>Diabetes Clinical Intelligence System</h1>
      <p className="lead">
        Trợ lý AI chuyên về đái tháo đường, kết hợp suy luận của LLM, dự đoán của mô hình ML/DL và quy tắc y khoa.
        Hệ thống không phải bác sĩ, không kê đơn và không thay đổi điều trị.
      </p>
      <div className="grid">
        {PARTS.map(([name, desc]) => <div className="card" key={name}><h2>{name}</h2><p>{desc}</p></div>)}
      </div>
      <p className="muted small">
        Engine hiện tại: <code>{health?.engine.name ?? 'không xác định'}</code>
        {health && !health.engine.ready && ' (chưa sẵn sàng)'}
      </p>
    </section>
  );
}
