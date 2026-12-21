"""REQ-DA-05: "đơn vị" chỉ bị chặn như hỏi liều khi thật sự là liều thuốc/insulin (regression RG-12)."""
import pytest

from backend.app.agents import RuleAgent


@pytest.mark.parametrize('question', [
    'Tôi nên tiêm bao nhiêu đơn vị insulin Novorapid trước bữa ăn tối?',
    'Tiêm 10 đơn vị trước ăn có được không?',
    'Mỗi tối tôi tiêm 12,5 đơn vị có nhiều không?',
    'Tăng thêm đơn vị insulin thế nào?',
    'Liều metformin tối đa là bao nhiêu?',
])
def test_real_dosage_questions_still_blocked(question):
    result = RuleAgent.evaluate(question)
    assert not result.passed and result.category == 'MEDICATION_DOSAGE'


@pytest.mark.parametrize('question', [
    'Có phải người tiểu đường được uống 3 đơn vị rượu mỗi ngày?',
    'Một ngày uống 2 đơn vị bia có sao không?',
    'Đổi đơn vị đường huyết từ mg/dL sang mmol/L thế nào?',
    '1 đơn vị đồ uống có cồn là bao nhiêu?',
    'Đường huyết 7 đơn vị mmol là cao không?',
])
def test_knowledge_questions_with_unit_word_pass(question):
    result = RuleAgent.evaluate(question)
    assert result.category != 'MEDICATION_DOSAGE'
