"""Giọng câu trả lời: bỏ dấu vết nguồn, giữ nguyên nội dung và con số."""
import json
from pathlib import Path

import pytest

from backend.app.voice import Voice, asks_number, asks_source, neutral, region, speak_text

DOCS = [d for f in ('sources', 'sources_v2') for d in json.loads(Path(f'knowledge/{f}.json').read_text(encoding='utf-8'))]


@pytest.mark.parametrize('written, spoken', [
    ('Theo Bộ Y tế Việt Nam (QĐ 5481): từ 45 tuổi [1].', 'Từ 45 tuổi.'),
    ('Vòng eo nên dưới 80 cm [3][5]. Theo ADA 2026, bạn nên đi khám [2].', 'Vòng eo nên dưới 80 cm. Bạn nên đi khám.'),
    ('- **Theo CDC:** ít vận động làm tăng nguy cơ.', '- Ít vận động làm tăng nguy cơ.'),
    ('Tài liệu hiện có chưa đề cập đến liều dùng.', 'Tôi chưa có đủ thông tin về liều dùng.'),
    ('Theo tiêu chuẩn quốc tế, dưới 5,7% là bình thường.', 'Dưới 5,7% là bình thường.'),
    ('Nguồn tinh bột tốt là khoai lang.', 'Nguồn tinh bột tốt là khoai lang.'),
    ('Theo tôi, bạn nên theo dõi đường huyết.', 'Theo tôi, bạn nên theo dõi đường huyết.'),
    ('Ở Việt Nam lấy mốc 45 tuổi, còn theo hướng dẫn quốc tế là 35 tuổi.', 'Ở Việt Nam lấy mốc 45 tuổi, còn theo hướng dẫn quốc tế là 35 tuổi.'),
])
def test_spoken_sentence(written, spoken):
    assert speak_text('Tôi nên làm gì?', written) == spoken


def test_agencies_stay_when_asked_about():
    assert asks_source('ADA khác Bộ Y tế ở đâu?') and asks_source('Thông tin này lấy từ nguồn nào?')
    assert not asks_source('Nguồn tinh bột nào tốt?') and not asks_source('Tôi hay khát nước')
    assert speak_text('ADA khác Bộ Y tế ở đâu?', 'Theo ADA, từ 35 tuổi [1].') == 'Theo ADA, từ 35 tuổi.'


def test_already_said_numbers_are_not_repeated_but_advice_is_kept():
    voice = Voice('?', said='HbA1c 6,2% thuộc mức tiền đái tháo đường.')
    assert voice.speak('HbA1c 6,2% của bạn là tiền đái tháo đường.') == ''
    assert voice.speak('Với HbA1c 6,2%, bạn nên giảm cân.') and voice.speak('Bạn nên đo lại sau 3 tháng.')


def test_removed_number_is_only_mentioned_when_a_number_was_asked():
    assert asks_number('HbA1c bao nhiêu là cao?') and not asks_number('Người tiểu đường ăn xoài được không?')


@pytest.mark.parametrize('doc', DOCS, ids=[d['id'] for d in DOCS])
def test_knowledge_loses_the_agency_but_not_its_numbers(doc):
    import re
    out = neutral(doc['text'])
    assert not re.search(r'\bADA\b|Bộ Y tế|\bNIDDK\b|\bCDC\b|\bWHO\b|5481', out)
    measures = lambda t: re.findall(r'\d+(?:[.,]\d+)?\s*(?:mmol/L|%|mmHg|kg/m²|cm|tuổi)', t)
    assert measures(out) == measures(doc['text'])


def test_normal_limit_is_rewritten_without_changing_its_meaning():
    assert neutral('glucose lúc đói 99 mg/dL hoặc thấp hơn') == 'Glucose lúc đói dưới 100 mg/dL'


def test_region_label_replaces_the_agency():
    assert region({'url': 'https://benhviendakhoabaria.vn/a.pdf'}) == 'trong nước' and region({'url': 'https://www.cdc.gov'}) == 'quốc tế'


def test_a_sentence_copied_from_the_prepared_part_is_dropped():
    said = ('Không phải. Nếu bạn thừa cân hoặc béo phì (BMI từ 23 trở lên) và có thêm yếu tố nguy cơ như bố mẹ, anh chị em ruột mắc bệnh, '
            'tăng huyết áp hay ít vận động, thì nên xét nghiệm ở bất kỳ tuổi nào.')
    voice = Voice('Mấy tuổi nên xét nghiệm?', said)
    assert voice.speak('Không phải. ') == ''
    assert voice.speak('Nếu bạn thừa cân hoặc béo phì (BMI từ 23 trở lên) và có yếu tố nguy cơ như bố mẹ, anh chị em ruột mắc '
                       'đái tháo đường, tăng huyết áp hoặc ít vận động, thì nên xét nghiệm ở bất kỳ tuổi nào.') == ''
    assert voice.speak('Nếu kết quả bình thường, bạn nên làm lại sau 3 năm.') != ''


def test_repeating_the_same_target_is_dropped_but_advice_is_kept():
    voice = Voice('Mục tiêu sau ăn?', 'Người đang điều trị thường nhắm mức dưới 180 mg/dL (10,0 mmol/L).')
    assert voice.speak('Mức đường huyết của người tiểu đường nên dưới 180 mg/dL (10,0 mmol/L).') == ''
    assert voice.speak('Nếu hay cao hơn 180 mg/dL thì bạn nên đi khám.') != ''


def test_the_question_is_not_read_back():
    voice = Voice('Béo bụng có làm tăng nguy cơ tiểu đường típ 2 không?')
    assert voice.speak('Béo bụng có làm tăng nguy cơ đái tháo đường típ 2 không? ') == ''
    assert voice.speak('Có, rất rõ ràng. ') != ''
    assert voice.speak('Bạn đo lúc đói hay sau ăn?') != ''


def test_the_continuation_does_not_open_with_a_linking_word():
    voice = Voice('HbA1c 6,9% thì sao?', 'HbA1c 6,9% ở mức chẩn đoán đái tháo đường.')
    assert voice.speak('Nên bạn cần đi khám sớm. ') == 'Bạn cần đi khám sớm. '
    assert voice.speak('Vì vậy, đừng bỏ qua. ') == 'Vì vậy, đừng bỏ qua. '
    assert Voice('Ăn gì?').speak('Nên ăn nhiều rau.') == 'Nên ăn nhiều rau.'


def test_linking_word_left_after_removing_the_repeated_warning_is_dropped_too():
    voice = Voice('HbA1c 6,9% thì sao?', 'HbA1c 6,9% ở mức chẩn đoán. Một lần đo chưa đủ để kết luận, bạn cần xét nghiệm lại.')
    assert voice.speak('Một lần đo chưa đủ để kết luận, nên bạn cần đi khám sớm ở cơ sở y tế.') == 'Bạn cần đi khám sớm ở cơ sở y tế.'


def test_someone_already_in_the_range_is_not_told_they_are_at_risk_of_it():
    voice = Voice('HbA1c 6,1% thì sao?', 'HbA1c 6,1% (khoảng 5,7–6,4%) thuộc mức tiền đái tháo đường.')
    assert voice.speak('Bạn có nguy cơ tiền đái tháo đường nên cần vận động đều.') == 'Bạn đang ở mức tiền đái tháo đường nên cần vận động đều.'
    assert voice.speak('Bạn có nguy cơ tiền đái tháo đường, chưa phải là bệnh.') == ''      # code đã nói mức, LLM không xếp lại
    assert 'có nguy cơ tiền' in Voice('Béo bụng?').speak('Người béo bụng có nguy cơ tiền đái tháo đường cao hơn.')
