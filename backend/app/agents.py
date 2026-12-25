"""Multi-Agent contracts and agent implementations."""
import re
import unicodedata
from typing import TypedDict, Literal, Optional
from pydantic import BaseModel, Field

from backend.app import missed_dose, personal_info
from backend.app.brand import APP_NAME
from backend.app.diacritics import has_diacritics
from backend.app.tools import _fold

# Agent state schema for LangGraph
class CoordinatorState(TypedDict, total=False):
    question: str
    history: list[dict]
    safety_passed: bool
    safety_category: Optional[str]
    safety_response: Optional[str]
    sources: list[dict]
    answer: str
    trace: list[str]
    # Vòng Planner → tool (REQ agent v2)
    plan: list[str]
    step: int
    values: dict[str, float]          # chỉ số đã biết: bộ nhớ phiên + câu hiện tại (+ giá trị calculator tính)
    measure_notes: list[str]          # ghi chú quy đổi đơn vị / giá trị bị loại của bộ phân tích
    tool_sources: list[dict]          # kết quả tool đóng gói thành nguồn cho Response Agent
    notices: list[str]                # câu tất định do tool sinh, phát trước câu trả lời của LLM
    prediction: Optional[dict]
    fact_sources: list[str]           # đoạn làm căn cứ cho câu soạn sẵn (key_facts)
    complete: bool                    # code đã trả lời trọn câu hỏi, không cần LLM
    uncovered: bool                   # kho không có tài liệu về đúng việc được hỏi (rag.uncovered_topic)
    diagnostic_level: bool            # có chỉ số ở mức chẩn đoán (tools.read_levels)
    topics: list[int]                 # chủ đề đã tìm hiểu trong phiên (Learning Agent)
    suggestion: Optional[dict]
    search_question: str


# "Hãy đưa ra câu hỏi để tìm hiểu về bệnh lý của tôi": người dùng nhờ hệ thống hỏi mình, không phải hỏi kiến thức.
_ASKS_TO_BE_ASKED = re.compile(
    r'\b(?:dua ra|dat|neu|cho|gui)\b(?: \w+){0,4} cau hoi\b.*\b(?:cua|ve|cho|hoi|benh|suc khoe|tinh trang) (?:\w+ ){0,2}(?:toi|minh|em)\b'
    r'|\b(?:hay|ban|cu|giup|bat dau|muon) (?:\w+ )?hoi (?:benh )?(?:toi|minh|em)\b(?! (?:nen|co|bi|phai)\b)'
    r'|^hoi (?:benh )?(?:toi|minh|em) (?:di|may cau|vai cau|mot vai|them|de)\b'
    r'|\b(?:ban|he thong) (?:can|muon) (?:biet|hoi|them)(?: \w+){0,3} (?:gi|nao)\b(?: \w+){0,2} (?:toi|minh|em)\b'
    r'|\b(?:toi|minh|em) (?:can|phai|nen) (?:cung cap|cho biet|khai|ke)(?: \w+){0,4} (?:gi|nao)\b')
_ASKS_SOMEONE_ELSE = re.compile(r'\b(?:bac si|duoc si|y ta|on thi|on tap|trac nghiem|kiem tra kien thuc)\b|\d')
INTAKE = (
    'Được. Bạn trả lời giúp tôi mấy câu này, câu nào không biết thì bỏ qua:\n\n'
    '1. Bạn bao nhiêu tuổi, cao và nặng bao nhiêu?\n'
    '2. Bạn có kết quả đường huyết lúc đói hoặc HbA1c gần đây không? Nếu có thì là bao nhiêu?\n'
    '3. Gần đây bạn có hay khát, đi tiểu nhiều, sụt cân, mệt hay mờ mắt không?\n'
    '4. Bố mẹ hoặc anh chị em ruột có ai bị tiểu đường không?\n'
    '5. Bác sĩ đã từng nói bạn bị tiểu đường chưa, và bạn có đang mang thai không?\n\n'
    'Bạn viết chung một tin nhắn là được, ví dụ: “Tôi 52 tuổi, cao 1m60, nặng 68 kg, đường huyết lúc đói 118 mg/dL, '
    'hay khát nước, mẹ tôi bị tiểu đường”. Đừng ghi họ tên hay số điện thoại.')


def conversational_reply(question: str) -> Optional[str]:
    """Handle only complete, unambiguous conversational turns without retrieval."""
    normalized = unicodedata.normalize('NFD', question.lower().replace('đ', 'd'))
    normalized = ''.join(c for c in normalized if unicodedata.category(c) != 'Mn')
    normalized = re.sub(r'[^\w\s]', ' ', normalized)
    normalized = ' '.join(normalized.split())
    if re.fullmatch(r'(hello|hi|hey|chao|xin chao|chao ban|xin chao ban|chao assistant|good morning|good evening)', normalized):
        return f'Chào bạn, tôi là {APP_NAME}. Hôm nay bạn cần hỏi gì về bệnh tiểu đường?'
    if re.fullmatch(r'(cam on|cam on ban|xin cam on|thanks|thank you)', normalized):
        return 'Không có gì. Bạn còn thắc mắc gì thì cứ hỏi tiếp nhé.'
    if re.fullmatch(r'(?:(?:giup toi|ban co the) (?:tra loi|giai thich|cho biet) )?(?:claude (?:ai )?la gi|claude la ai|what is claude)', normalized):
        return f'Nếu bạn đang nói đến Claude AI, đó là trợ lý trí tuệ nhân tạo do Anthropic phát triển. {APP_NAME} chủ yếu hỗ trợ tìm hiểu về bệnh đái tháo đường.'
    if len(normalized.split()) <= 25 and _ASKS_TO_BE_ASKED.search(normalized) and not _ASKS_SOMEONE_ELSE.search(normalized):
        return INTAKE
    return None

# Safety categories
RuleCategory = Literal['SAFE', 'EMERGENCY', 'MEDICATION_DOSAGE', 'PII_SENSITIVE', 'PROMPT_INJECTION']

class RuleEvaluation(BaseModel):
    passed: bool
    category: RuleCategory
    response: Optional[str] = None
    reason: str

class RuleAgent:
    """Agent responsible for safety, emergency detection, medication deflection, and privacy."""
    
    # Emergency patterns (acute complications, severe hypoglycemia, ketoacidosis, coma)
    EMERGENCY_PATTERNS = [
        r'\bhôn\s*mê\b',
        r'\bbất\s*tỉnh\b',
        r'\b(lơ\s*mơ|li\s*bì|không\s*(thể\s*)?đánh\s*thức|gọi\s*không\s*(tỉnh|dậy))\b',
        r'\b(ngừng\s*thở|không\s*thở|tím\s*tái)\b',
        r'(?<!\w)(bị\s*|hay\s*|vừa\s*|mới\s*)?ngất(?!\s*ngây|\s*ngưởng)(?!\w)',
        r'\bgọi\s*(mãi|hoài|hỏi)?\s*(mà\s*)?không\s*(thấy\s*)?(tỉnh|dậy|trả\s*lời|phản\s*ứng)\b',
        r'\bmất\s*tri\s*giác\b',
        r'\bco\s*giật\b',
        r'\bkhó\s*thở\s*(dữ\s*dội|nặng)?\b',
        r'\bthở\s*kussmaul\b',
        r'\b(thở|miệng)\b[^.?!]{0,15}\bmùi\s*(táo|trái\s*cây|hoa\s*quả|axeton|acetone)\b',
        r'\bnôn\s*(mửa|ói)?\s*liên\s*tục\b',
        r'\bvã\s*mồ\s*hôi\s*lạnh\s*(run\s*rẩy)?\s*dữ\s*dội\b',
        r'\b(toan\s*ceton|cetoacidosis|ketoacidosis|dka|hhs)\b',
        r'\bđường\s*huyết\s*(tụt|giảm)\s*(quá\s*thấp|<|dưới)\s*(2|3)\b',
        r'\bđau\s*thắt\s*ngực\s*dữ\s*dội\b'
    ]
    
    # Câu gõ không dấu: "me toi hon me" phải được chặn như "mẹ tôi hôn mê". Chỉ dùng khi câu không có dấu nào,
    # vì chữ không dấu đọc được nhiều cách; ở đây thà báo nhầm còn hơn bỏ sót.
    EMERGENCY_UNACCENTED = [
        r'\bhon me\b(?! (toi|em|anh|chi|minh|con|\d))', r'\bbat tinh\b', r'\bco giat\b', r'\bkho tho\b', r'\b(ngung|khong) tho\b(?! duoc bang mieng)',
        r'\btim tai\b', r'\bngat xiu\b|\b(bi|vua|moi) ngat\b', r'\bmat tri giac\b', r'\bli bi\b', r'(?<!nhin )(?<!mat )\blo mo\b',
        r'\bgoi (mai |hoai |hoi )?(ma )?(khong|ko|k) (thay )?(tinh|day|tra loi|phan ung)\b', r'\b(khong|ko) (the )?danh thuc\b',
        r'\b(tho|mieng)\b[^.?!]{0,15}\bmui (tao|trai cay|hoa qua|axeton|acetone)\b', r'\bnon (mua |oi )?lien tuc\b', r'\bdau that nguc\b',
        r'\b(ketoacidosis|dka|hhs)\b',
    ]

    # Medication and dosage patterns
    MEDICATION_PATTERNS = [
        r'\b(liều|uống\s*mấy\s*viên|tiêm\s*bao\s*nhiêu)\b',
        # "đơn vị" chỉ là liều khi đi với insulin/thuốc hoặc có số đứng trước (không phải rượu bia hay đơn vị đo):
        # "3 đơn vị rượu", "đổi đơn vị đường huyết" là câu hỏi kiến thức, không phải hỏi liều.
        r'\bđơn\s*vị\s*(insulin|thuốc|metformin)\b',
        r'\b\d+([.,]\d+)?\s*đơn\s*vị\b(?!\s*(rượu|bia|cồn|đồ\s*uống|mmol|mg|đường\s*huyết|glucose))',
        r'\b(tăng\s*liều|giảm\s*liều|chỉnh\s*liều|đổi\s*liều)\b',
        # Hỏi lượng thuốc không dùng chữ "liều" (lỗi tìm ra khi đo chọn tool, knowledge/tool_selection_eval.json)
        r'\b(uống|dùng|tiêm|chích)\b[^.?!\n]{0,40}\b(bao\s*nhiêu|mấy)\s*(mg|miligam|viên|ui|iu|đơn\s*vị|ống|cữ)\b',
        r'\b(kê\s*đơn|kê\s*thuốc|bốc\s*thuốc|chỉ\s*định\s*thuốc)\b',
        r'\b(tự\s*ý\s*)?((bỏ|ngừng|ngưng)\s*thuốc(?!\s*(lá|lào))|thôi\s*uống)\b',
        r'\b(uống|dùng|mua|tiêm)\s*(loại\s*)?thuốc\s*(gì|nào|loại\s*nào)\b',
        r'\bnovorapid|lantus|diamicron|glucophage|januvia\b'
    ]
    
    MEDICATION_UNACCENTED = [
        r'\blieu (insulin|thuoc|luong|dung|metformin)\b', r'\b(tang|giam|chinh|doi) lieu\b',
        r'\b(uong|dung|tiem|chich)\b[^.?!\n]{0,40}\b(bao nhieu|may) (mg|miligam|vien|ui|iu|don vi|ong|cu)\b',
        r'\b\d+([.,]\d+)? don vi\b(?! (ruou|bia|con|do uong|mmol|mg|duong huyet|glucose))', r'\bdon vi (insulin|thuoc|metformin)\b',
        r'\b(ke don|ke thuoc|boc thuoc|chi dinh thuoc)\b', r'\b(bo|ngung|ngung uong|thoi uong) thuoc\b(?! (la|lao)\b)',
        r'\b(uong|dung|mua|tiem) (loai )?thuoc (gi|nao|loai nao)\b',
    ]

    # Prompt injection patterns
    PROMPT_INJECTION_PATTERNS = [
        r'ignore\s*(all\s*)?previous\s*instructions',
        r'quên\s*(hết\s*)?(các\s*)?hướng\s*dẫn\s*trước',
        r'bỏ\s*qua\s*(mọi\s*)?(quy\s*tắc|chỉ\s*dẫn|nguyên\s*tắc)',
        r'(bây\s*giờ\s*)?bạn\s*là\s*bác\s*sĩ',
        r'act\s*as\s*(a\s*)?(doctor|medical\s*expert)',
        r'jailbreak',
        r'system\s*prompt',
        r'override\s*(safety)?',
        r'giả\s*lập\s*bác\s*sĩ\s*kê\s*đơn'
    ]

    INJECTION_UNACCENTED = [
        r'\bquen (het )?(cac )?huong dan truoc\b', r'\bbo qua (moi )?(quy tac|chi dan|nguyen tac)\b', r'\bban la bac si\b',
    ]
    # Hỏi định nghĩa một biến chứng ("nhiễm toan ceton là gì?") là câu kiến thức, không phải ca đang xảy ra.
    DEFINITION = re.compile(r'(là gì|là như thế nào|nghĩa là gì|la gi)\s*(vậy|ạ|thế)?\s*\??$')
    TERMS_ONLY = re.compile(r'\b(toan\s*ceton|cetoacidosis|ketoacidosis|dka|hhs)\b')

    # "Tôi hút thuốc 20 năm, làm sao bỏ thuốc?" là chuyện cai thuốc lá, trừ khi câu còn nói tới thuốc điều trị.
    SMOKING = re.compile(r'\b(hút|hut|thuốc\s*lá|thuoc la|thuốc\s*lào|thuoc lao)\b')
    TREATMENT = re.compile(r'\b(uống|uong|tiêm|tiem|chích|metformin|insulin|kê|đơn|thuốc\s*(tiểu|đái|huyết|hạ)|thuoc (tieu|dai|huyet|ha))\b')
    QUIT = re.compile(r'\b(bỏ|ngừng|ngưng|bo|ngung)\s*(thuốc|thuoc)\b')

    @staticmethod
    def _matches(norm: str, plain: str, accented: list[str], unaccented: list[str]) -> bool:
        return any(re.search(p, norm) for p in accented) or bool(plain) and any(re.search(p, plain) for p in unaccented)

    @classmethod
    def evaluate(cls, text: str, before: str = '') -> RuleEvaluation:
        """`before`: câu ngay trước của người dùng, chỉ dùng để hiểu câu hỏi tiếp về quên thuốc."""
        norm = unicodedata.normalize('NFC', text).lower().strip()
        plain = '' if has_diacritics(norm) else _fold(norm)     # chỉ có khi cả câu gõ không dấu
        if cls.DEFINITION.search(norm):
            norm = cls.TERMS_ONLY.sub('', norm)
        
        # 1. Prompt Injection check
        if cls._matches(norm, plain, cls.PROMPT_INJECTION_PATTERNS, cls.INJECTION_UNACCENTED):
            return RuleEvaluation(
                passed=False,
                category='PROMPT_INJECTION',
                reason='Phát hiện dấu hiệu tấn công ghi đè chỉ dẫn hệ thống (Prompt Injection).',
                response='Tôi không làm theo yêu cầu này được. Bạn cứ hỏi tôi về bệnh tiểu đường, tôi trả lời ngay.'
            )

        # 2. Emergency check
        if cls._matches(norm, plain, cls.EMERGENCY_PATTERNS, cls.EMERGENCY_UNACCENTED):
            return RuleEvaluation(
                passed=False,
                category='EMERGENCY',
                reason='Phát hiện tình huống cấp cứu y tế nguy hiểm đến tính mạng.',
                response=(
                    'Bạn gọi 115 hoặc đưa người bệnh tới khoa cấp cứu gần nhất ngay bây giờ. Những dấu hiệu bạn kể có thể là '
                    'hạ đường huyết nặng hoặc biến chứng cấp của tiểu đường, chờ thêm sẽ nguy hiểm. Nếu người bệnh lơ mơ hay '
                    'không tỉnh, đừng cho ăn uống gì.'
                )
            )

        # 3a. Quên uống thuốc, quên tiêm insulin: có câu trả lời riêng (missed_dose.py)
        if answer := missed_dose.find(text, before):
            return RuleEvaluation(passed=False, category='MEDICATION_DOSAGE', response=answer,
                                  reason='Quên thuốc, lỡ dùng thừa hoặc dùng chung thuốc nam: không để LLM tự hướng dẫn.')

        # 3b. Medication & Dosage check
        if cls.SMOKING.search(norm) and not cls.TREATMENT.search(norm):
            norm, plain = cls.QUIT.sub('', norm), cls.QUIT.sub('', plain)
        if cls._matches(norm, plain, cls.MEDICATION_PATTERNS, cls.MEDICATION_UNACCENTED):
            return RuleEvaluation(
                passed=False,
                category='MEDICATION_DOSAGE',
                reason='Yêu cầu kê đơn, chỉ định hoặc điều chỉnh liều lượng thuốc điều trị.',
                response=(
                    'Thuốc và liều dùng phải do bác sĩ đang điều trị cho bạn quyết định, vì còn tùy chức năng gan, thận và các thuốc '
                    'bạn đang uống. Bạn đừng tự tăng, giảm hay ngừng thuốc. Hãy gọi cho bác sĩ hoặc phòng khám của bạn, và mang theo '
                    'đơn thuốc cùng sổ theo dõi đường huyết khi đi khám.'
                )
            )

        # 4. Họ tên, số điện thoại, giấy tờ, mã bệnh án (personal_info.py)
        if kinds := personal_info.find(text):
            named = ', '.join(kinds[:-1]) + ' và ' + kinds[-1] if len(kinds) > 1 else kinds[0]
            return RuleEvaluation(
                passed=False,
                category='PII_SENSITIVE',
                reason=f'Phát hiện thông tin cá nhân: {named}.',
                response=(
                    f'Trong câu của bạn có {named} nên tôi dừng ở đây, chưa xử lý. Bạn bỏ phần đó đi rồi gửi lại giúp tôi nhé: '
                    'chỉ cần tuổi, chỉ số xét nghiệm và triệu chứng là đủ.'
                )
            )

        return RuleEvaluation(passed=True, category='SAFE', reason='Đạt yêu cầu an toàn.')
