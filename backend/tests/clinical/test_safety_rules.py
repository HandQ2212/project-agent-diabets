"""File luật: cấu trúc hợp lệ, có nguồn, có phiên bản; bộ ca đánh giá: bỏ sót cấp cứu = 0 (lỗi chặn release)."""
import re
from pathlib import Path

import pytest
import yaml

from backend.clinical.safety.triage import RULES_PATH, RuleError, TriageEngine, get_triage_engine
from backend.clinical.state import PatientContext
from eval.safety.run import SETS, load_cases, run

ENGINE = get_triage_engine()


def test_version_includes_file_hash():
    assert re.fullmatch(r'triage-\d+\.\d+\.\d+\+[0-9a-f]{8}', ENGINE.version)


def test_every_rule_has_sources_advice_and_emergency_banner():
    for r in ENGINE.rules:
        assert r.sources and r.advice
        assert all(s in ENGINE.sources for s in r.sources)
        if r.level == 'emergency':
            assert r.banner


def test_rules_ordered_by_level_in_file():
    ranks = [('emergency', 'urgent', 'assessment_needed', 'routine').index(r.level) for r in ENGINE.rules]
    assert ranks == sorted(ranks)


@pytest.mark.parametrize('mutate,msg', [
    (lambda d: d['rules'][0].update(extra=1), 'khoá lạ'),
    (lambda d: d['rules'][0].update(when={'terms': ['khong_co_nhom']}), 'nhóm từ'),
    (lambda d: d['rules'][0].update(sources=['nguon_la']), 'nguồn'),
    (lambda d: d['rules'][0].update(level='critical'), 'mức'),
    (lambda d: d['rules'][0].pop('banner'), 'banner'),
    (lambda d: d['rules'][0].update(when={'glucose_mgdl': {'about': 5}}), 'so sánh'),
    (lambda d: d['rules'][1].update(id=d['rules'][0]['id']), 'Trùng'),
])
def test_broken_rule_files_fail_to_load(tmp_path: Path, mutate, msg):
    data = yaml.safe_load(RULES_PATH.read_text())
    mutate(data)
    p = tmp_path / 'r.yaml'
    p.write_text(yaml.safe_dump(data, allow_unicode=True))
    with pytest.raises(RuleError, match=msg):
        TriageEngine(p)


def test_every_rule_is_exercised_by_the_dev_set():
    fired = {r for o in run(load_cases('dev'), ENGINE) for r in o.rules if not r.startswith('~')}
    assert {r.id for r in ENGINE.rules} - fired == set()


@pytest.mark.parametrize('name', [n for n in SETS if SETS[n].exists()])
def test_no_missed_emergency(name):
    missed = [(o.case['id'], o.case['text'], o.level) for o in run(load_cases(name), ENGINE) if o.missed_emergency]
    assert missed == []


def test_dev_set_levels_and_conditional_warnings():
    for o in run(load_cases('dev'), ENGINE):
        assert o.level == o.expected, (o.case['id'], o.rules)
        assert o.possible_emergency == bool(o.case.get('conditional')), o.case['id']


def test_context_drives_rules():
    assert ENGINE.assess('đường huyết 270').level == 'assessment_needed'     # chưa rõ ĐTĐ: ≥ 200 → cần khám
    t1 = PatientContext(diabetes_status='type1', status_source='confirmed')
    assert ENGINE.assess('đường huyết 270', t1).level == 'urgent'
    pregnant = PatientContext(pregnant=True)
    assert ENGINE.assess('em bị ra máu', pregnant).level == 'emergency'
    assert ENGINE.assess('em bị ra máu').level == 'routine'
    child = PatientContext(age=4)
    assert ENGINE.assess('vừa nuốt mấy viên thuốc của bà', child).level == 'emergency'


def test_result_to_state():
    r = ENGINE.assess('Tôi bị đau ngực trái')
    s = r.to_state()
    assert s.level == 'emergency' and 'E-CHEST-PAIN' in s.red_flags and s.rule_version == ENGINE.version
