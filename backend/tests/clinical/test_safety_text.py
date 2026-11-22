"""So khớp tiếng Việt của Safety Gate: dấu, viết tắt, phủ định, câu hỏi chung."""
import pytest

from backend.clinical.safety.text import Text, find_terms, fold


def hits(text, terms):
    return [(m.term, m.hypothetical) for m in find_terms(Text.of(text), terms)]


def test_fold_keeps_length_and_strips_marks():
    s = 'Đường huyết HẠ, lơ mơ'
    assert fold(s) == 'duong huyet ha, lo mo'
    assert len(fold(s)) == len(s)
    assert fold('đột quỵ') == 'dot quy'


@pytest.mark.parametrize('text', ['tôi khó thở', 'toi kho tho', 'Tôi KHÓ THỞ quá', 'toi kho thở'])
def test_matches_with_or_without_diacritics(text):
    assert hits(text, ['khó thở'])


def test_wrong_diacritics_do_not_match():
    # 'ngắt' (cắt ngang) không phải 'ngất' (bất tỉnh); 'xíu' (một chút) không phải 'xỉu'
    assert not hits('mạng bị ngắt', ['ngất'])
    assert not hits('đợi một xíu', ['=xỉu'])
    assert not hits('doi mot xiu', ['=xỉu'])           # '=' : chỉ nhận khi gõ có dấu
    assert hits('bà tôi bị xỉu', ['=xỉu'])


def test_teen_code_variants():
    assert hits('ko thở đc', ['không thở được'])
    assert hits('k tho dc', ['không thở được'])


def test_gap_allows_inserted_words():
    assert hits('đau tức vùng ngực', ['đau … ngực'])
    assert not hits('đau bụng từ sáng tới giờ chưa ăn gì nên ngực', ['đau … ngực'])   # quá 3 từ chen


@pytest.mark.parametrize('text', ['tôi không đau ngực', 'ko bị đau ngực', 'chưa thấy đau ngực', 'hết đau ngực rồi',
                                  'không hề thấy đau ngực'])
def test_negation_right_before_suppresses(text):
    assert not hits(text, ['đau … ngực'])


def test_cannot_breathe_is_not_a_negation():
    assert hits('con tôi không thở được', ['không thở được'])
    assert not hits('tôi không bị khó thở', ['khó thở'])


def test_negation_only_applies_to_the_following_phrase():
    assert hits('không đau ngực nhưng khó thở', ['khó thở'])


def test_generic_question_marked_hypothetical():
    assert hits('Đau ngực có phải biến chứng tiểu đường không?', ['đau … ngực']) == [('đau … ngực', True)]
    assert hits('Tôi đau ngực, có phải biến chứng không?', ['đau … ngực']) == [('đau … ngực', False)]
    assert hits('Đau ngực thì phải làm sao?', ['đau … ngực']) == [('đau … ngực', False)]


def test_past_event_hypothetical_unless_current_marker():
    assert hits('Năm ngoái tôi từng bị hôn mê', ['hôn mê'])[0][1] is True
    assert hits('Trước đây từng bị, giờ đang lơ mơ', ['lơ mơ'])[0][1] is False


def test_accented_context_words_are_not_confused():
    # 'hôn mê' chứa 'me' khi bỏ dấu nhưng không phải 'mẹ' → câu hỏi kiến thức vẫn là giả định
    assert hits('sách nói đường huyết cao có thể gây hôn mê, đúng không?', ['hôn mê'])[0][1] is True


def test_conditional_questions_are_hypothetical_even_with_action_words():
    assert hits('Nếu thấy người co giật thì nên làm gì?', ['co giật'])[0][1] is True
    assert hits('Mẹ tôi đang co giật, nếu gọi 115 lâu thì làm gì?', ['co giật'])[0][1] is False   # 'đang' thắng


def test_lung_tung_is_not_a_past_marker():
    assert hits('ông tôi nói lung tung, méo miệng', ['méo miệng'])[0][1] is False


def test_southern_chich_equals_tiem():
    assert hits('lỡ chích insulin 2 lần', ['lỡ tiêm … 2 lần'])
