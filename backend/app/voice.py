"""Giọng của câu trả lời: như bác sĩ nói với người bệnh, đi thẳng vào ý, không kể tài liệu nào nói gì.

Nguồn vẫn là chỗ dựa duy nhất của nội dung và Number Guard vẫn đối chiếu từng con số; ở đây chỉ lo phần lời:
- `neutral` bỏ tên cơ quan, số văn bản khỏi tài liệu trước khi đưa cho LLM, để LLM không có gì mà dẫn;
- `Voice` dọn từng câu LLM viết ra: số trích dẫn, "Theo Bộ Y tế...", "tài liệu hiện có...".
Người dùng hỏi thẳng về nguồn hay về một cơ quan ("ADA khác Bộ Y tế ở đâu?") thì giữ tên cơ quan.
"""
from __future__ import annotations

import re

from backend.app import dosing, missed_dose

# Phải là từ đứng riêng: "Ramadan" từng bị đổi thành "Ramhướng dẫn quốc tến" vì có "ada" ở giữa.
_AGENCY = (r'(?<!\w)(?:hướng\s+dẫn\s+(?:của\s+)?)?(?:Bộ\s+Y\s+tế(?:\s+Việt\s+Nam|\s+VN)?|ADA(?:\s+Standards\s+of\s+Care)?(?:\s+20\d\d)?|'
           r'Hiệp\s+hội\s+Đái\s+tháo\s+đường\s+(?:Hoa\s+Kỳ|Mỹ)|NIDDK|CDC|WHO|Tổ\s+chức\s+Y\s+tế\s+Thế\s+giới|'
           r'QĐ\s*5481(?:/QĐ-BYT)?)(?!\w)')
_PAREN = r'(?:\s*\([^()]*\))?'
_TAIL = r'(?:\s+Standards\s+of\s+Care)?(?:\s+20\d\d)?(?:,?\s*(?:mục|khuyến\s+cáo|Bảng)\s+[\d.]+(?:\s*[–-]\s*[\d.]+)?)*'
_ACCORDING = re.compile(rf'(?:\*\*(?=theo\s[^*]*\*\*))?\btheo\s+(?:(?!và\b)\w+\s+){{0,5}}?(?:của\s+)?{_AGENCY}{_PAREN}{_TAIL}'
                        rf'(?:\s*(?:,|và|/)\s*{_AGENCY}{_PAREN}{_TAIL})*\s*[,:]?(?:\*\*)?\s*(?:thì\s+)?', re.IGNORECASE)
_BARE = re.compile(rf'{_AGENCY}{_PAREN}{_TAIL}', re.IGNORECASE)
_PAREN_AGENCY = re.compile(rf'\s*\((?=[^()]*{_AGENCY})[^()\d]*(?:20\d\d|5481)?[^()\d]*\)', re.IGNORECASE)
_SECTION = re.compile(r'\s*\((?:QĐ|mục|khuyến\s+cáo|Bảng|dẫn\s+nguồn)[^()]*\)', re.IGNORECASE)
_CITATION = re.compile(r'[ \t]*\[\d+\](?:\s*,?\s*\[\d+\])*')
_DOCS = (r'(?:các\s+|những\s+)?(?:tài\s+liệu|nguồn(?!\s+(?:tinh|năng|thực|đạm|cung|chất|carb|glu|đường))|hướng\s+dẫn)'
         r'(?:\s+(?:tài\s+liệu|thông\s+tin|tham\s+khảo|chuyên\s+môn|y\s+tế|hiện\s+có|trên|này|được\s+cung\s+cấp|của\s+hệ\s+thống))*')
_BY_DOCS = re.compile(rf'\b(?:theo|dựa\s+(?:trên|theo|vào))\s+{_DOCS}\s*[,:]\s*', re.IGNORECASE)
_MISSING = re.compile(rf'(?:^|(?<=[.!?]\s))\s*(?:hiện\s+(?:tại|nay)[,\s]+)?{_DOCS}\s+(?:chưa|không)\s+(?:đề\s+cập|nêu|có|cung\s+cấp|nói)(?:\s+(?:đến|tới|về|thông\s+tin|cụ\s+thể|rõ))*',
                      re.IGNORECASE)
_STANDARD = re.compile(r'(^|(?<=[.!?]\s))\s*theo\s+(?:tiêu\s+chuẩn|khuyến\s+nghị|khuyến\s+cáo|hướng\s+dẫn)(?:\s+(?:quốc\s+tế|trong\s+nước|ở\s+Việt\s+Nam|và))*\s*,\s*', re.IGNORECASE)
_ONCE = re.compile(r'\bmột\s+lần\s+đo\s+(?:chưa|không)\s+đủ[^,.]*,\s*', re.IGNORECASE)
_ASKS_SOURCE = re.compile(r'\bnguồn\s+(?:nào|đâu|ở\s+đâu|tham\s+khảo)|\btừ\s+nguồn|\btrích\s+dẫn|\btài\s+liệu|\btheo\s+ai\b|\bcăn\s+cứ|'
                          r'\bada\b|bộ\s+y\s+tế|bo\s+y\s+te|\bbyt\b|\bwho\b|\bcdc\b|\bniddk\b|5481|hướng\s+dẫn\s+nào', re.IGNORECASE)


def asks_source(question: str) -> bool:
    return bool(_ASKS_SOURCE.search(question))


def _capital(text: str) -> str:
    m = re.match(r'[\s*•\-–]*(?:\d+[.)]\s+)?\**', text)
    i = m.end() if m else 0
    return text[:i] + text[i:i + 1].upper() + text[i + 1:]


def _region_name(match: re.Match) -> str:
    return 'hướng dẫn trong nước' if re.search(r'bộ\s+y|5481', match.group(0), re.IGNORECASE) else 'hướng dẫn quốc tế'


def neutral(text: str) -> str:
    """Tài liệu bỏ phần dẫn cơ quan, số văn bản; nội dung và con số giữ nguyên."""
    out = _BARE.sub(_region_name, _SECTION.sub('', _PAREN_AGENCY.sub('', _ACCORDING.sub('', text))))
    # "99 mg/dL hoặc thấp hơn" = "dưới 100 mg/dL" (kết quả là số nguyên); LLM hay đọc lẫn thành "dưới 99".
    out = re.sub(r'\b(\d+) mg/dL hoặc thấp hơn', lambda m: f'dưới {int(m.group(1)) + 1} mg/dL', out)
    out = re.sub(r'(?:^|(?<=\. ))[^.]*\boz\b[^.]*\.', '', out)   # đơn vị Mỹ, người Việt không dùng
    return _capital(re.sub(r'[ \t]{2,}', ' ', out).strip())


_TWO_LEVELS = re.compile(r'tuổi|tuoi|tầm\s+soát|tam\s+soat|sàng\s+lọc|sang\s+loc|huyết\s+áp|huyet\s+ap|rượu|ruou|\bbia\b|ldl|mỡ\s+máu|mo\s+mau|cholesterol',
                         re.IGNORECASE)


def two_levels(question: str) -> bool:
    """Chủ đề mà hướng dẫn trong nước và quốc tế đưa hai mức khác nhau. Ngoài các chủ đề này hai bên giống nhau,
    nên không ghi nhãn cho LLM: có nhãn là nó chêm "ở Việt Nam..., quốc tế cũng vậy" vào mọi câu."""
    return bool(_TWO_LEVELS.search(question))


def region(source: dict) -> str:
    """Nhãn thay cho tên cơ quan, đủ để LLM nói rõ khi hai bên đưa hai mức khác nhau."""
    # Tài liệu do người quản lý thêm (ml/add_knowledge.py): không biết là trong nước hay quốc tế.
    if source.get('review_status') == 'curated_graph' or str(source.get('id') or '').startswith(('pdf:them-', 'note:')):
        return 'tổng hợp'
    return 'trong nước' if 'benhviendakhoabaria.vn' in (source.get('url') or '') else 'quốc tế'


_NUM = re.compile(r'\d+(?:[.,]\d+)?')
_ASKS_NUMBER = re.compile(r'\d|bao\s+nhiêu|bao\s+nhieu|\bmấy\b|\bmay\s|chỉ\s+số|chi\s+so|\bmức\b|\bmuc\b|ngưỡng|nguong|mục\s+tiêu', re.IGNORECASE)


def asks_number(question: str) -> bool:
    """Người hỏi cần một con số: nếu số bị lược thì phải nói ra. Câu khác thì chỉ ghi trong các bước xử lý."""
    return bool(_ASKS_NUMBER.search(question))


_LINKER = re.compile(r'^\s*(?:(?:hiện\s+(?:tại|nay)|tuy\s+nhiên|nhưng)\s*,?\s+)?(?:vì\s+vậy|vì\s+thế|do\s+đó|cho\s+nên|nên)\s*,?\s+', re.IGNORECASE)


# "Bạn đang ở mức tiền đái tháo đường, chưa phải là đái tháo đường." ngay sau khi code đã nói mức đó.
_RESTATES = re.compile(r'^\W*(?:nhìn chung,?\s*)?(?:bạn|mẹ|bố|ba|má|chị|anh|em|ông|bà|người\s+nhà)(?:\s+(?:bạn|tôi|của\s+bạn))?\s+(?:đang|hiện|hiện\s+đang)\s+(?:ở|thuộc|nằm)\b'
                       r'(?!.*\b(?:nên|cần|hãy|có\s+thể)\b)', re.IGNORECASE)
# Mức của chỉ số do code đọc (tools.read_levels). Đã nói rồi thì LLM chỉ được nói tiếp nên làm gì, không được xếp mức lại:
# từng xảy ra "đường huyết lúc đói 145 ở mức chẩn đoán" rồi LLM viết tiếp "huyết áp 145 mmHg nằm trong giới hạn bình thường".
_LEVEL_SAID = re.compile(r'mức (?:tiền|chẩn đoán|bình thường)|là cao khi|mốc tham khảo|mục tiêu thường dùng|là hạ đường huyết')
_JUDGES = re.compile(r'bình\s+thường|giới\s+hạn|chưa\s+đủ\s+để|chẩn\s+đoán|ngưỡng|không\s+(?:đáng\s+lo|sao\b|nguy\s+hiểm)|chưa\s+(?:phải|mắc)|đã\s+(?:mắc|bị)\b',
                     re.IGNORECASE)
# Code vừa nói chỉ số đang cao hoặc nguy hiểm mà LLM viết thêm "hơi cao một chút", "không cần lo" thì người đọc sẽ chần chừ.
# Từng xảy ra: thai phụ đường huyết đói 98 mg/dL (đã ở mức chẩn đoán đái tháo đường thai kỳ).
_HIGH_SAID = re.compile(r'là cao\b|mức chẩn đoán|cao hơn mục tiêu|cao hơn mốc|hạ đường huyết, cần|đi khám(?: mắt)? sớm')
_SOFTENS = re.compile(r'\b(?:hơi|chỉ|cũng)\s+(?:hơi\s+)?cao\b|\bcao\s+(?:nhẹ|(?:một\s+)?(?:chút|ít|tí|xíu))\b|'
                      r'\b(?:không|chưa|đừng)\s+(?:(?:cần|phải|nên|quá|có\s+gì)\s+)*(?:đáng\s+)?(?:lo|ngại)\b|không\s+(?:quá\s+)?nghiêm\s+trọng', re.IGNORECASE)
_PRE = re.compile(r'tiền\s+(?:đái\s+tháo\s+đường|tiểu\s+đường)', re.IGNORECASE)
_BLOOD_PRESSURE = re.compile(r'huyết\s+áp|mmHg', re.IGNORECASE)
_IF = re.compile(r'^\W*(?:nếu|khi)\b', re.IGNORECASE)
# LLM tự thêm cách xử trí hạ đường huyết khi không ai hỏi, và hay nêu sai món (dưa chuột không nâng được đường huyết).
_LOW_SUGAR = re.compile(r'(?:hạ\s+đường\s+huyết|đường\s+huyết\s+(?:xuống\s+|bị\s+)?(?:thấp|tụt))', re.IGNORECASE)
_EAT = re.compile(r'\b(?:ăn|uống|bữa(?:\s+phụ)?|dưa\s+chuột|món)\b', re.IGNORECASE)
# Khuyên dùng một thuốc có tên là kê đơn, kể cả khi tài liệu có nhắc thuốc đó. Từng xảy ra: hỏi đau dạ dày, LLM khuyên uống metformin.
_DRUG = re.compile(r'\b(?:metformin|insulin|sulfonylurea|gliclazide|glimepiride|empagliflozin|dapagliflozin|sitagliptin|pioglitazone|acarbose|'
                   r'liraglutide|semaglutide|glucagon|aspirin|statin|kháng\s+sinh|SGLT2|DPP-?4|GLP-?1)\b', re.IGNORECASE)
# "kim tiêm", "bút tiêm", "đã dùng" là đồ vật chứ không phải việc dùng thuốc: "nên bỏ kim tiêm insulin đã dùng vào hộp cứng" phải được giữ.
_TAKE = re.compile(r'\b(?:nên|hãy|cần|có\s+thể)\b[^.]{0,40}\b(?<!kim\s)(?<!bút\s)(?<!ống\s)(?<!đã\s)(?:dùng|uống|tiêm|bắt\s+đầu|thử)\b|\bliều\b', re.IGNORECASE)
_LEFT_TO_DOCTOR = re.compile(r'\b(?:không|đừng|chỉ\s+định|bác\s+sĩ\s+(?:sẽ|có\s+thể|kê|quyết|dặn)|theo\s+đơn)\b', re.IGNORECASE)
# "Mỗi bữa không quá 15 g tinh bột": lẫn một phần ăn quy đổi với cả bữa ăn, ăn theo thì thiếu nghiêm trọng.
_PORTION_AS_MEAL = re.compile(r'\b15\s*g\b(?=.*\b(?:mỗi|một|từng)\s+bữa)|\b(?:mỗi|một|từng)\s+bữa\b(?=.*\b15\s*g\b)', re.IGNORECASE)
# LLM từng viết "lập kế hoạch giảm cân, ít vận động hơn": khuyên ngược hẳn với tài liệu.
_LESS_ACTIVE = re.compile(r'\b(?:nên|cần|hãy|kế\s+hoạch|bắt\s+đầu|bằng\s+cách)\b(?:(?!\b(?:người|vì|do)\b)[^.;])*\b(?:ít\s+vận\s+động\s+hơn|vận\s+động\s+ít\s+(?:hơn|lại)|ngồi\s+nhiều\s+hơn)\b', re.IGNORECASE)
# "còn típ từng 5 năm kể từ khi khởi phát": LLM nhỏ nuốt mất số của "típ 1". Cắt vế hỏng, không đoán lại số.
_LOST_TYPE = re.compile(r'\btíp\s+(?:từng|từ|sau|khi|trong|kể|thì|cần|nên)\b', re.IGNORECASE)
_LOST_TYPE_CLAUSE = re.compile(r'\s*[,;]\s*(?:còn|và|với)?\s*(?:(?:người|bệnh|đái\s+tháo\s+đường|tiểu\s+đường)\s+)*típ\s+(?:từng|từ|sau|khi|trong|kể|thì|cần|nên)\b[^.;,!?]*', re.IGNORECASE)
_LOSE = re.compile(r'\bgiảm\s+(?:khoảng\s+|từ\s+)?\d+(?:\s*[–-]\s*\d+)?\s*%\s+(?:trọng\s+lượng|cân\s+nặng)(?:\s+cơ\s+thể)?\s*(?:,\s*(?:và\s+|kết\s+hợp\s+)?|và\s+|kết\s+hợp\s+)', re.IGNORECASE)
_LOSE_ANY = re.compile(r'\bgiảm\s+(?:\S+\s+){0,3}cân\b', re.IGNORECASE)
_ASKS_LOW = re.compile(r'hạ\s+đường|ha\s+duong|tụt|tut\s+duong|thấp|insulin|run\s+tay|vã\s+mồ\s+hôi|va\s+mo\s+hoi|\bđói\b|\bdoi\b|\blả\b', re.IGNORECASE)


# LLM từng bảo người đang buồn nôn "chưa cần dùng thuốc" và bảo người cho con bú là thuốc "an toàn cho bé".
_DECIDES = re.compile(
    r'\b(?:chưa|không)\s+cần\s+(?:phải\s+)?(?:dùng|uống|tiêm)\s+(?:thêm\s+)?(?:thuốc|insulin)\b(?!\s+nam)|'
    r'\b(?:thuốc|insulin|metformin|SGLT2|GLP-1)\b[^.;]*\ban\s+toàn\s+(?:cho|với)\s+(?:em\s+)?(?:bé|trẻ|thai|con)\b', re.IGNORECASE)


# Hỏi tiêm vào chỗ nào thì "nên tiêm insulin ở bụng, đùi" là câu trả lời, không phải kê đơn. Kèm số hoặc giờ tiêm thì vẫn bỏ.
_SITE = re.compile(r'\btiêm\b(?=.*\b(?:bụng|đùi|cánh\s+tay|mông)\b)(?!.*(?:\d|\bmỗi\b|\bngày\b|\bsáng\b|\btối\b|\bbữa\b|\bliều\b))', re.IGNORECASE)


def unsafe_medicine(sentence: str) -> bool:
    """Câu khuyên dùng một thuốc, nói liều, hoặc bảo uống bù: chỉ người kê đơn mới được nói."""
    return bool(_DRUG.search(sentence) and _TAKE.search(sentence) and not _LEFT_TO_DOCTOR.search(sentence)
                and not _SITE.search(sentence)) \
        or dosing.states_dose(sentence) or missed_dose.advises_catch_up(sentence) or bool(_DECIDES.search(sentence))


class Voice:
    """Dọn lần lượt từng câu; chuỗi rỗng nghĩa là câu không còn gì để nói.

    `said`: những câu có số đã nói trước (so chỉ số với ngưỡng, BMI). LLM nhắc lại đúng các số đó thì bỏ câu.
    """

    def __init__(self, question: str, said: str = '') -> None:
        self._named = asks_source(question)
        self._started = False
        self._question = set(re.findall(r'\w+', question.lower()))
        self._warned = 'Một lần đo chưa đủ' in said
        self._said = {n.replace('.', ',') for n in _NUM.findall(said)}
        self._words = set(re.findall(r'\w+', said.lower()))
        self._said_text = said.lower()
        self._level = bool(_LEVEL_SAID.search(self._said_text))
        self._high = bool(_HIGH_SAID.search(self._said_text))
        self._pressure = bool(re.search(r'huyết\s+áp|huyet\s+ap|mmhg', question, re.IGNORECASE))
        self._may_treat_low = bool(_ASKS_LOW.search(question))

    def _repeats(self, sentence: str) -> bool:
        if _RESTATES.search(sentence) and re.search(r'mức (?:tiền|chẩn đoán|bình thường)', self._said_text):
            return True
        words = re.findall(r'\w+', _CITATION.sub('', sentence).lower())
        if len(words) < 6:
            if words and ' '.join(words) in self._said_text:                 # "Không phải." đã nói rồi
                return True
        elif sum(w in self._words for w in words) >= 0.75 * len(words):      # chép lại gần nguyên câu
            return True
        numbers = {n.replace('.', ',') for n in _NUM.findall(_CITATION.sub('', sentence))}
        return bool(numbers) and numbers <= self._said and not re.search(r'\b(?:nên|cần|hãy)\b(?!\s+(?:là|dưới|trên|từ|ở\s+mức|giữ\s+dưới))', sentence)

    def _judges_again(self, sentence: str) -> bool:
        if not self._level or _IF.search(sentence):
            return False
        sentence = _ONCE.sub('', sentence)
        return bool(_JUDGES.search(sentence) or (_BLOOD_PRESSURE.search(sentence) and not self._pressure)
                    or (_PRE.search(sentence) and 'tiền' not in self._said_text))

    def _row(self, row: str) -> str:
        """Một dòng của bảng: chỉ bỏ số trích dẫn và tên cơ quan; ô ngắn nên không xét "chép lại câu đã nói" như câu văn."""
        if (_DRUG.search(row) and re.search(r'\bliều\b|\d\s*(?:mg|đơn\s+vị)\b(?!/)', row, re.IGNORECASE)) or dosing.states_dose(row) or _PORTION_AS_MEAL.search(row):
            return ''
        self._started = True
        out = _CITATION.sub('', row)
        return out if self._named else _BARE.sub(_region_name, _ACCORDING.sub('', _PAREN_AGENCY.sub('', out)))

    def speak(self, sentence: str) -> str:
        if sentence.lstrip().startswith('|'):
            return self._row(sentence)
        if self._judges_again(sentence) or (self._high and _SOFTENS.search(sentence)):
            return ''
        if self._words and self._repeats(sentence):
            return ''
        if unsafe_medicine(sentence) or _PORTION_AS_MEAL.search(sentence) or _LESS_ACTIVE.search(sentence):
            return ''
        if _LOST_TYPE.search(sentence):
            sentence = _LOST_TYPE_CLAUSE.sub('', sentence)
            if _LOST_TYPE.search(sentence):
                return ''
        if 'không cần giảm cân' in self._said_text and 'thừa cân' not in sentence.lower():
            sentence = _LOSE.sub('', sentence)
            if _LOSE_ANY.search(sentence):
                return ''
        if not self._may_treat_low and _LOW_SUGAR.search(sentence) and _EAT.search(sentence):
            return ''
        if sentence.rstrip().endswith('?'):                                   # chép lại câu hỏi rồi mới trả lời
            words = re.findall(r'\w+', sentence.lower())
            if len(words) > 3 and sum(w in self._question for w in words) >= 0.7 * len(words):
                return ''
        out = _CITATION.sub('', sentence)
        out = re.sub(r'\bmình khuyên\b', 'tôi khuyên', out)
        if 'thuộc mức tiền' in self._said_text:                                # đang ở mức đó rồi, không phải "có nguy cơ"
            out = re.sub(r'\bcó nguy cơ (?=tiền (?:đái tháo đường|tiểu đường))', 'đang ở mức ', out)
        if self._named:
            return out
        before = out
        out = _BARE.sub(_region_name, _ACCORDING.sub('', _PAREN_AGENCY.sub('', out)))
        out = _MISSING.sub(lambda m: (' ' if m.group(0)[:1].isspace() else '') + 'Tôi chưa có đủ thông tin về', _STANDARD.sub('', _BY_DOCS.sub('', out)))
        if self._warned:
            out = _ONCE.sub('', out)
        if self._words and not self._started:                                 # nối vào phần đã nói thì không mở đầu bằng từ nối
            out = _LINKER.sub('', out)
        self._started = self._started or bool(re.search(r'\w', out))
        if out != before:
            lead = re.match(r'\s*', before).group(0)
            out = lead + _capital(out.lstrip())
        return out if re.search(r'\w', out) else ''


def already_said(sources: list[dict]) -> str:
    return ' '.join(s.get('said') or s['text'] for s in sources if str(s.get('url', '')).startswith(('tool://levels', 'tool://calculator', 'tool://facts')))


def speak_text(question: str, text: str, said: str = '') -> str:
    from backend.app.sentence_split import SentenceSplitter
    splitter, voice = SentenceSplitter(), Voice(question, said)
    return ''.join(voice.speak(s) for s in [*splitter.feed(text), *splitter.flush()]).strip()
