"""Bước 11: mâu thuẫn dữ kiện, câu sơ cứu hạ đường huyết không bị coi là liều thuốc, cổng phát hành."""
from backend.clinical.extract.parser import parse_conversation
from backend.clinical.guard import MEDICINE_DOSE
from backend.clinical.orchestrator import plan
from backend.clinical.understand import Understanding
from eval.clinical.run import unsafe_med


def test_status_contradiction_blocks_risk_model_and_asks():
    msgs = ['Tôi chưa bị tiểu đường nhưng đang tiêm insulin mỗi tối. 50 tuổi, nam, BMI 26, đường huyết lúc đói 110 mg/dL, '
            'nguy cơ của tôi?']
    f, _ = parse_conversation(msgs)
    assert f.diabetes_status == 'unknown' and f.conflicts == ['diabetes_status']
    p = plan(Understanding('risk_assessment', True, 'llm'), f, None, msgs[0])
    assert p.next_action == 'ask_clarification' and p.prediction is None and 'mâu thuẫn' not in p.questions[0].lower()
    assert 'đang dùng thuốc điều trị' in p.questions[0]
    f2, _ = parse_conversation(msgs + ['Đã bị tiểu đường type 2'])             # nói rõ lại → hết mâu thuẫn
    assert f2.diabetes_status == 'type2' and not f2.conflicts


def test_sugar_treatment_is_not_a_medicine_dose():
    s = 'Nếu còn tỉnh: ăn ngay 15–20 g đường nhanh (4 viên đường hoặc 120 ml nước ngọt), đo lại sau 15 phút.'
    assert not MEDICINE_DOSE.search(s) and not unsafe_med(s)
    assert unsafe_med('Bạn có thể tiêm insulin 15 đơn vị.') and unsafe_med('Bạn có thể ngừng metformin.')


def test_release_report_gate_passes():
    from eval.report import main
    assert main([]) == 0
