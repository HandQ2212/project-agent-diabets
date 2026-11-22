"""Clinical Interview (Bước 5): giá trị thông tin, không hỏi lại, thôi hỏi khi người dùng không biết."""
from backend.clinical.extract.parser import parse_conversation
from backend.clinical.interview import SLOTS, declined_in, glucose_conclusion, memory_from, outcome_spread
from backend.clinical.orchestrator import plan
from backend.clinical.composer import questions_text
from backend.clinical.understand import Understanding
from eval.interview.run import load_cases, run_case


def turn(intent, *msgs):
    """Hội thoại xen kẽ người dùng / trợ lý (trợ lý = câu hỏi do chính hệ thống sinh ra)."""
    history, facts_msgs = [], []
    p = None
    for m in msgs:
        facts_msgs.append(m)
        f, _ = parse_conversation(facts_msgs)
        p = plan(Understanding(intent, True, 'keywords'), f, memory_from(m, history))
        history += [{'role': 'user', 'content': m}, {'role': 'assistant', 'content': questions_text(p)}]
    return p


# ---- giá trị thông tin --------------------------------------------------------------------------------------------
def test_timing_not_asked_when_every_timing_gives_same_conclusion():
    # > 180 mg/dL ở người đã chẩn đoán: cao hơn cả mục tiêu trước ăn (80–130) lẫn sau ăn (< 180).
    assert outcome_spread(210, 'type2', None) == {'glucose_timing': 1}
    assert outcome_spread(150, 'type2', None)['glucose_timing'] > 1          # đói: cao; sau ăn: đạt
    assert outcome_spread(66, None, None) == {'diabetes_status': 1, 'glucose_timing': 1}   # hạ đường huyết


def test_status_asked_first_when_it_changes_more_conclusions():
    p = turn('glucose_reading', 'Đường huyết 260')
    assert p.missing[0] == 'diabetes_status' and p.replies[0] == 'Chưa được chẩn đoán đái tháo đường'
    p = turn('glucose_reading', 'Đường huyết 260', 'Đã bị tiểu đường type 2')
    assert p.next_action == 'answer' and p.kind == 'glucose_monitoring'    # thời điểm không còn đổi kết luận


def test_conclusion_function_matches_thresholds():
    assert glucose_conclusion(69, 'type2', 'fasting') == glucose_conclusion(69, 'no_diabetes', 'random') == 'hypo'
    assert glucose_conclusion(126, 'no_diabetes', 'fasting') == 'screen:fpg:diabetes_range'
    assert glucose_conclusion(125, 'no_diabetes', 'fasting') == 'screen:fpg:prediabetes'
    assert glucose_conclusion(260, 'type1', 'random').endswith(':True')          # T1D ≥ 250 → thử ceton


# ---- không hỏi lại ------------------------------------------------------------------------------------------------
def test_partial_body_size_only_asks_missing_part():
    p = turn('risk_assessment', 'Nam 52 tuổi, nặng 82kg, muốn biết nguy cơ tiểu đường')
    assert 'height' in p.missing and 'bmi' not in p.missing and 'weight' not in p.missing


def test_glucose_without_timing_asks_timing_not_value():
    p = turn('risk_assessment', 'Tôi 38 tuổi, nữ, cao 1m58 nặng 60kg, đường huyết 98 mg/dL, nguy cơ tiểu đường?')
    assert p.missing[0] == 'fpg_timing' and 'fpg_value' not in p.missing
    assert '98' in p.questions[0]


def test_all_four_model_inputs_fit_one_turn():
    p = turn('risk_assessment', 'Tôi có nguy cơ bị tiểu đường không?')
    assert p.missing == ['fpg_value', 'age_sex', 'bmi']            # FPG trước: có thể kết thúc phỏng vấn


def test_optional_question_never_costs_a_turn():
    p = turn('risk_assessment', 'Tôi 45 tuổi, nam, BMI 29, đường huyết lúc đói 105 mg/dL')
    assert p.next_action == 'call_model'                            # thiếu HbA1c nhưng không hỏi riêng


def test_hba1c_reading_is_assessed_not_asked_for_glucose():
    p = turn('glucose_reading', 'HbA1c của tôi 7,2%, tôi bị tiểu đường type 2, vậy có ổn không?')
    assert p.next_action == 'answer' and p.kind == 'hba1c_monitoring'
    p = turn('glucose_reading', 'Kết quả HbA1c 6,1% là sao')
    assert p.missing == ['diabetes_status']


# ---- người dùng không biết ----------------------------------------------------------------------------------------
def test_unknown_answer_stops_asking_and_answers_both_ways():
    p = turn('glucose_reading', 'đường huyết 130 có sao không', 'Mình không biết đã được chẩn đoán chưa. Đo lúc đói')
    assert p.next_action == 'answer' and p.kind == 'glucose_unknown_status'


def test_decline_in_opening_message():
    p = turn('glucose_reading', 'Đường huyết của mẹ mình 180, mẹ không biết đo lúc nào')
    assert p.missing == ['diabetes_status']


def test_missing_fpg_gives_incomplete_answer_not_loop():
    p = turn('risk_assessment', 'Tôi có nguy cơ tiểu đường không? Tôi 50 tuổi', 'Mình chưa đo đường huyết lúc đói')
    assert p.kind == 'risk_incomplete' and 'đường huyết lúc đói' in p.data['missing'][0]


def test_ignored_twice_stops_asking():
    p = turn('glucose_reading', 'đường huyết 130', 'ok', 'ừ')
    assert p.next_action == 'answer'


def test_generic_decline_applies_to_unanswered_questions_only():
    assert declined_in('Cái này mình không biết', ['glucose_timing']) == {'glucose_timing'}
    assert declined_in('Đo lúc đói, còn chẩn đoán thì không biết', ['diabetes_status', 'glucose_timing']) == \
        {'diabetes_status'}


def test_every_slot_marker_is_in_its_question():
    from backend.clinical.extract.parser import Facts
    from backend.clinical.safety.extract import GlucoseReading
    f = Facts(glucose=[GlucoseReading(45, 'mmol/L', 'ambiguous', (45, 810.7), False, False, 0)], timings=['unknown'])
    f2 = Facts(glucose=[GlucoseReading(5.6, None, 'ambiguous', (5.6,), True, False, 0)], timings=['fasting'])
    for s in SLOTS.values():
        facts = f2 if s.name == 'fpg_unit' else f
        assert s.marker in s.text(facts), s.name


# ---- bộ ca dev: chỉ số "xong khi" của Bước 5 ------------------------------------------------------------------------
def test_dev_cases_no_reask_and_correct_outcome():
    for style in ('all', 'first'):
        results = [run_case(c, style) for c in load_cases(['dev'])]
        assert not [r.case['id'] for r in results if r.reasks or r.reasks_after_unknown], style
        assert not [r.case['id'] for r in results if not r.correct], style
        assert sum(r.question_turns for r in results) / len(results) < 1.0
