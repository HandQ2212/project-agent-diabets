/** Câu trả lời mẫu trên Trang chủ. Tạo lại bằng cách ghi đúng một lượt của /api/chat/stream, không viết tay. */
import type { ChatTurn } from './types.ts';

export const SAMPLE_DATE = '24/12/2026';
export const SAMPLE_QUESTION = "Béo bụng có làm tăng nguy cơ tiểu đường típ 2 không?";
export const SAMPLE: ChatTurn = {
  "role": "assistant",
  "content": "Có, rất rõ ràng. Vòng eo lớn, đặc biệt là béo bụng, làm tăng nguy cơ mắc đái tháo đường típ 2 vì nó liên quan đến kháng insulin – cơ chế chính gây ra bệnh này. Với người trưởng thành, mục tiêu vòng eo nên dưới 80 cm (nữ) và dưới 90 cm (nam). Bạn nên đo vòng eo và kết hợp với việc kiểm tra BMI để đánh giá rủi ro, rồi cùng bác sĩ hoặc chuyên gia dinh dưỡng lập kế hoạch giảm cân phù hợp.",
  "sources": [
    {
      "title": "CDC: Các yếu tố nguy cơ của đái tháo đường típ 2",
      "url": "https://www.cdc.gov/diabetes/risk-factors/index.html",
      "topic": "Yếu tố nguy cơ",
      "review_status": "curated",
      "fetched_at": null,
      "publisher": "CDC"
    },
    {
      "title": "Bộ Y tế, QĐ 5481/QĐ-BYT (30/12/2020) Hướng dẫn chẩn đoán và điều trị đái tháo đường típ 2, trang 14: 2.2. Đái tháo đường típ 2",
      "url": "https://benhviendakhoabaria.vn/sites/default/files/files/tin-tuc/5481_dai_thao_duong_type_2.pdf#page=14",
      "topic": "Hướng dẫn Bộ Y tế (QĐ 5481, nguyên văn PDF)",
      "review_status": "curated",
      "fetched_at": null,
      "publisher": null
    },
    {
      "title": "Vòng eo và mục tiêu giảm cân (Bộ Y tế Việt Nam, QĐ 5481)",
      "url": "https://benhviendakhoabaria.vn/sites/default/files/files/tin-tuc/5481_dai_thao_duong_type_2.pdf#page=30",
      "topic": "Vòng eo và kiểm soát cân nặng (Bộ Y tế VN)",
      "review_status": "curated",
      "fetched_at": null,
      "publisher": "Bộ Y tế"
    },
    {
      "title": "BMI từ bao nhiêu là thừa cân với người Việt? (Bộ Y tế Việt Nam, QĐ 5481)",
      "url": "https://benhviendakhoabaria.vn/sites/default/files/files/tin-tuc/5481_dai_thao_duong_type_2.pdf#page=11",
      "topic": "Yếu tố nguy cơ",
      "review_status": "curated",
      "fetched_at": null,
      "publisher": "Bộ Y tế"
    },
    {
      "title": "Đồ thị tri thức Neo4j: Béo bụng (vòng eo lớn), Đái tháo đường típ 2, Thừa cân, béo phì",
      "url": "https://benhviendakhoabaria.vn/sites/default/files/files/tin-tuc/5481_dai_thao_duong_type_2.pdf#page=30",
      "topic": "Đồ thị tri thức",
      "review_status": "curated_graph",
      "fetched_at": null,
      "publisher": null,
      "facts": [
        {
          "from": "Béo bụng (vòng eo lớn)",
          "type": "INCREASES_RISK_OF",
          "to": "Đái tháo đường típ 2"
        },
        {
          "from": "Thừa cân, béo phì",
          "type": "INCREASES_RISK_OF",
          "to": "Đái tháo đường típ 2"
        },
        {
          "from": "Béo bụng (vòng eo lớn)",
          "type": "ASSOCIATED_WITH",
          "to": "Kháng insulin"
        },
        {
          "from": "Béo bụng (vòng eo lớn)",
          "type": "MONITORED_BY",
          "to": "Vòng eo",
          "threshold": "mục tiêu: < 80 cm (nữ), < 90 cm (nam) theo Bộ Y tế"
        },
        {
          "from": "Đái tháo đường típ 2",
          "type": "ASSOCIATED_WITH",
          "to": "Gan nhiễm mỡ liên quan rối loạn chuyển hóa (MASLD)"
        },
        {
          "from": "Đái tháo đường típ 2",
          "type": "CAN_CAUSE",
          "to": "Tăng áp lực thẩm thấu (HHS)"
        },
        {
          "from": "Kháng insulin",
          "type": "CAUSES",
          "to": "Đái tháo đường típ 2"
        },
        {
          "from": "Hội chứng chuyển hóa",
          "type": "INCREASES_RISK_OF",
          "to": "Đái tháo đường típ 2"
        },
        {
          "from": "Sinh con nặng trên khoảng 4 kg",
          "type": "INCREASES_RISK_OF",
          "to": "Đái tháo đường típ 2"
        },
        {
          "from": "Tiền sử bệnh tim mạch do xơ vữa",
          "type": "INCREASES_RISK_OF",
          "to": "Đái tháo đường típ 2"
        }
      ]
    },
    {
      "title": "Giá trị đường huyết bình thường, tiền đái tháo đường và đái tháo đường (bảng NIDDK, dẫn nguồn ADA)",
      "url": "https://www.niddk.nih.gov/health-information/diabetes/overview/tests-diagnosis",
      "topic": "Giá trị đường huyết bình thường",
      "review_status": "curated",
      "fetched_at": null,
      "publisher": "NIDDK"
    }
  ],
  "trace": [
    "Coordinator",
    "Rule Agent",
    "Rule Agent (Approved)",
    "Planner Agent (Knowledge Agent → Knowledge Graph Agent → Learning Agent)",
    "Knowledge Agent (Retrieved 3 sources)",
    "Knowledge Graph Agent (10 facts, +1 linked docs)",
    "Learning Agent (DQN gợi ý: Theo dõi sức khỏe)",
    "Response Agent (Cited Generation)",
    "Response Agent (Number check: passed)"
  ],
  "done": true
};
