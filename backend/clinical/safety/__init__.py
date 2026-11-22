"""Safety Gate / Triage (Bước 3): luật có phiên bản trong rules/*.yaml, chạy tất định trước mọi bước khác."""
from backend.clinical.safety.triage import TriageEngine, TriageResult, get_triage_engine

__all__ = ['TriageEngine', 'TriageResult', 'get_triage_engine']
