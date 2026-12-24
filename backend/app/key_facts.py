"""Những con số hay được hỏi nhất ("bình thường là bao nhiêu", "mấy tuổi nên xét nghiệm") được nói bằng câu soạn sẵn.

Đây là chỗ sai một con số là hại người đọc, mà LLM nhỏ lại hay lẫn mức này với mức kia. Câu soạn sẵn nằm ở
knowledge/key_facts.json, mỗi câu ghi đoạn tài liệu làm căn cứ; LLM chỉ viết tiếp vì sao và nên làm gì.
"""
from __future__ import annotations

import functools
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from backend.app.diacritics import has_diacritics
from backend.app.tools import PREGNANT, _fold

KNOWLEDGE = Path(__file__).resolve().parents[2] / 'knowledge'
_CLAIM = re.compile(r'(?<![a-z\d,.])(\d+(?:[.,]\d+)?)(?![a-z\d])\s*(mg/dl|mmol/l|%)?')
_ASKS_IF = re.compile(r'\b(co phai|dung khong|phai khong|dung chua|duoc khong|co dung)\b')
_PREGNANT = PREGNANT


@dataclass(frozen=True)
class KeyFact:
    id: str
    text: str
    source_ids: tuple[str, ...]
    next: str = ''     # việc nên làm, đưa cho LLM diễn đạt lại
    verdict: bool = False     # đã trả lời đúng/sai cho con số người hỏi đưa ra
    whole: bool = False       # bảng so sánh soạn sẵn: trả lời trọn, LLM không viết thêm


@functools.lru_cache
def load() -> list[dict]:
    return json.loads((KNOWLEDGE / 'key_facts.json').read_text(encoding='utf-8'))['facts']


@functools.lru_cache
def documents() -> dict[str, dict]:
    docs = [d for name in ('sources.json', 'sources_v2.json') for d in json.loads((KNOWLEDGE / name).read_text(encoding='utf-8'))]
    return {d['id']: {**d, 'review_status': None} for d in [*docs, *_pdf_passages()]}


def _pdf_passages() -> list[dict]:
    """Các đoạn PDF và trang web được câu soạn sẵn dẫn tới. Chúng chỉ có trong file Cypher, không có trong sources*.json."""
    plans = json.loads((KNOWLEDGE / 'daily_plan.json').read_text(encoding='utf-8'))['nguon']
    wanted = {i for ids in [*(f['sources'] for f in load()), *plans.values()] for i in ids if i.startswith(('pdf:', 'web:'))}
    found = []
    with (KNOWLEDGE / 'knowledge_graph.cypher').open(encoding='utf-8') as lines:
        for line in lines:
            m = re.match(r'MERGE \(n:`Document` \{`id`: "((?:pdf|web):[^"]+)"', line)
            if m and m.group(1) in wanted:
                fields = {k: json.loads(v) for k, v in re.findall(r'`(title|url|text|topic|date)`: ("(?:[^"\\]|\\.)*")', line)}
                found.append({'id': m.group(1), **fields})
    return found


def _verdict(question: str, limit: dict[str, float]) -> str:
    """Người hỏi đưa sẵn một con số để hỏi đúng hay sai: so với mức thật rồi trả lời ngay câu đó."""
    if not _ASKS_IF.search(question):
        return ''
    claims = [(float(value.replace(',', '.')), unit) for value, unit in _CLAIM.findall(question)]
    units = {unit for _, unit in claims if unit}
    unit = next((u for u in limit if u in units), next(iter(limit)))
    values = [v for v, u in claims if u in ('', unit)]
    if not values:
        return ''
    return 'Không phải. ' if max(values) > limit[unit] else 'Đúng rồi. '


_ASKS_MORE = re.compile(r'\b(vi sao|tai sao|giai thich|khac nhau|va)\b')


def answers_all(question: str) -> bool:
    """Câu chỉ hỏi đúng điều đã soạn sẵn. Hỏi thêm "vì sao", hay hỏi hai việc một lúc, thì để LLM nói tiếp.

    LLM diễn đạt lại câu soạn sẵn từng làm sai nghĩa: "không phải nguyên nhân duy nhất" thành "không phải là nguyên nhân"."""
    return not _ASKS_MORE.search(_fold(question))


_COMPARES = re.compile(r'\b(so sanh|phan biet|khac (nhau|gi|the nao|cho nao|o dau|ra sao))\b')
_TABLE_PLAIN = re.compile(r'\b((lam|lap|ke|ve|tao|dang|theo|cho|xem|bang) bang|bang (so sanh|tom tat|tong hop|phan biet|cac muc|chi so))\b')
# Câu chỉ nhờ kẻ bảng ("làm bảng so sánh giúp tôi"), không nói bảng về cái gì: nội dung nằm ở câu hỏi trước.
_ABOUT_NOTHING = re.compile(r'\b(lam|lap|ke|ve|tao|cho|toi|minh|em|chau|ban|bang|so|sanh|phan|biet|di|duoc|khong|nhe|nha|giup|ngan|gon|dang|thanh|theo|hay|co|the|mot|cai|ra|nay|do|tren|hai|loai|2|3|'
                            r'chua|xin|hien|thi|trinh|bay|lai|duoi|roi|a|oi|voi|xem|dum|cac|noi|dung|ay|vua|hoi|nao|vao|sao|van|thay|tao|muon|nhin|cot)\b')


def asks_table(question: str) -> bool:
    """Người hỏi muốn xem bảng. Có dấu thì chữ "bảng" là đủ; không dấu thì "bang" còn là "bằng" nên cần cả cụm."""
    if has_diacritics(question):
        return bool(re.search(r'\bbảng\b(?!\s+(?:anh|cân))', unicodedata.normalize('NFC', question).lower()))
    return bool(_TABLE_PLAIN.search(_fold(question)))


def wants_table(question: str) -> bool:
    """Hỏi so sánh hoặc nhờ kẻ bảng: câu trả lời nên có bảng."""
    return asks_table(question) or bool(_COMPARES.search(_fold(question)))


def render_table(rows: list[list[str]]) -> str:
    line = lambda cells: '| ' + ' | '.join(cells) + ' |'
    return '\n'.join([line(rows[0]), '|' + ' --- |' * len(rows[0]), *map(line, rows[1:])])


def table_topic(question: str, asked: list[str]) -> str:
    """"Kẻ bảng đi" không nói về cái gì: lấy câu hỏi gần nhất có nội dung."""
    if not wants_table(question) or re.search(r'\w', _ABOUT_NOTHING.sub(' ', _fold(question))):
        return question
    before = next((q for q in reversed(asked[-3:]) if re.search(r'\w', _ABOUT_NOTHING.sub(' ', _fold(q)))), '')
    return f'{before} {question}'.strip()


def find_followup_table(question: str, asked: list[str]) -> KeyFact | None:
    """"Làm bảng so sánh với típ 2 đi" sau câu hỏi về típ 1: câu này nói một vế, câu trước nói vế kia."""
    if not asked or not wants_table(question):
        return None
    fact = _match(f'{asked[-1]} {question}')
    q = ' ' + _fold(question) + ' '
    named = fact and fact.whole and any(w in q for f in load() if f['id'] == fact.id for group in f['all'] for w in group)
    return fact if named else None


_PUNCTUATION = re.compile(r'[?!.,;:]+(?=\s|$)')
_HOW_MUCH = re.compile(r'\b(may|bao nhieu)\b')


def find(question: str, previous: str = '') -> KeyFact | None:
    """`previous`: câu người dùng hỏi ngay trước, để câu nối "vậy một tuần mấy lon?" vẫn hiểu là đang hỏi bia."""
    fact = _match(question)
    if fact is None and previous and len(question.split()) <= 7 and _HOW_MUCH.search(_fold(question)):
        before = _match(previous)
        return before if before and before.id == 'ruou-bia' and not _PREGNANT.search(_fold(question)) else None
    return fact


def _match(question: str) -> KeyFact | None:
    q = ' ' + _PUNCTUATION.sub(' ', _fold(question)) + ' '     # có khoảng trắng hai đầu để "tap ta " khác "tap tai nha"
    pregnant = bool(_PREGNANT.search(q))       # số liệu chung không dùng cho người mang thai; chỉ xét các câu soạn riêng cho họ
    for fact in load():
        if pregnant and not fact.get('pregnancy'):
            continue
        if fact.get('table'):
            groups = fact['all_table'] if asks_table(question) and 'all_table' in fact else fact['all']
            if wants_table(question) and all(any(w in q for w in group) for group in groups) and not any(w in q for w in fact['none']):
                return KeyFact(fact['id'], fact['text'] + '\n\n' + render_table(fact['table']), tuple(fact['sources']), fact['next'], whole=True)
        elif all(any(w in q for w in group) for group in fact['all']) and not any(w in q for w in fact['none']):
            lead = _verdict(q, fact['limit']) if fact.get('limit') else ''
            opening = lead or fact.get('opening', '')      # "Không phải. Vẫn uống được..." nghe mâu thuẫn, nên chỉ dùng một trong hai
            return KeyFact(fact['id'], opening + fact['text'], tuple(fact['sources']), fact['next'], bool(lead), whole=fact.get('whole', False))
    return None
