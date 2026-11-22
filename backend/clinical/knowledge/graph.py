"""Knowledge Graph nhẹ (Bước 6): thực thể (bệnh, triệu chứng, xét nghiệm, biến chứng, yếu tố nguy cơ, dự phòng) và quan
hệ có nguồn (`source` = id tài liệu trong corpus.yaml).

Hai việc:
- `link(text)`: nhận ra thực thể trong câu (bí danh, có/không dấu — cùng bộ so khớp với Safety Gate).
- `neighbors(entity, rel)`: truy vấn quan hệ cho agent chuyên môn ở Bước 7 (vd. triệu chứng của DKA).
- `docs_for(text)`: tài liệu nguồn của các quan hệ chạm tới thực thể trong câu → một danh sách xếp hạng cho RRF.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from backend.clinical.safety.text import Text, find_terms

GRAPH_PATH = Path(__file__).with_name('graph.yaml')


@dataclass(frozen=True)
class Relation:
    src: str
    type: str
    dst: str
    source: str


class KnowledgeGraph:
    def __init__(self, path: Path = GRAPH_PATH, doc_ids: set[str] | None = None):
        raw = yaml.safe_load(path.read_text(encoding='utf-8'))
        self.entities = {e['id']: e for e in raw['entities']}
        self.relations = [Relation(r['from'], r['type'], r['to'], r['source']) for r in raw['relations']]
        for r in self.relations:
            if r.src not in self.entities or r.dst not in self.entities:
                raise ValueError(f'Quan hệ trỏ tới thực thể không có: {r}')
            if doc_ids is not None and r.source not in doc_ids:
                raise ValueError(f'Quan hệ có nguồn không có trong kho: {r.source}')
        self.aliases = {eid: sorted({e['name'].lower(), *(a.lower() for a in e.get('aliases', []))}, key=len, reverse=True)
                        for eid, e in self.entities.items()}

    def link(self, text: str) -> list[str]:
        t = Text.of(text)
        return [eid for eid, names in self.aliases.items() if find_terms(t, names, negatable=False)]

    def neighbors(self, entity: str, rel: str | None = None) -> list[tuple[str, str]]:
        """(quan hệ, thực thể kia) — cả hai chiều."""
        out = [(r.type, r.dst) for r in self.relations if r.src == entity and (rel is None or r.type == rel)]
        out += [(r.type, r.src) for r in self.relations if r.dst == entity and (rel is None or r.type == rel)]
        return out

    def docs_for(self, text: str) -> list[str]:
        """Tài liệu nguồn của quan hệ chạm tới thực thể trong câu; nhiều thực thể khớp hơn → xếp trước. Bỏ thực thể quá
        chung (đái tháo đường) — gần như câu nào cũng có, không phân biệt được tài liệu."""
        ents = [e for e in self.link(text) if e != 'dtd']
        votes: Counter = Counter()
        for r in self.relations:
            hit = (r.src in ents) + (r.dst in ents)
            if hit:
                votes[r.source] += hit
        return [d for d, _ in votes.most_common()]


@lru_cache(maxsize=1)
def get_graph() -> KnowledgeGraph:
    from backend.clinical.knowledge.corpus import get_corpus
    return KnowledgeGraph(doc_ids={d.id for d in get_corpus().documents})
