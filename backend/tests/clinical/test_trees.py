import pytest

from backend.clinical.predictive.trees import TreeEnsemble, f32

# Cây tay: gốc tách x0 < 0.5 (cover 10) → lá 1 (cover 4) | nút tách x1 < 0.5 (cover 6) → lá 2 (3) | lá 4 (3)
TREE = {'left': [1, -1, 3, -1, -1], 'right': [2, -1, 4, -1, -1], 'feature': [0, 0, 1, 0, 0],
        'threshold': [0.5, 0, 0.5, 0, 0], 'value': [0, 1, 0, 2, 4], 'cover': [10, 4, 6, 3, 3]}


def test_predict_follows_splits():
    ens = TreeEnsemble([TREE], base_margin=0.1)
    assert ens.margin([0, 0]) == pytest.approx(1.1)
    assert ens.margin([1, 0]) == pytest.approx(2.1)
    assert ens.margin([1, 1]) == pytest.approx(4.1)


def test_shapley_values_match_hand_computation():
    # E(∅)=0,4·1+0,6·3=2,2; E({0})=3; E({1})=0,4·1+0,6·4=2,8; E({0,1})=4
    # φ0 = ½(3−2,2)+½(4−2,8)=1,0; φ1 = ½(2,8−2,2)+½(4−3)=0,8
    phi, bias = TreeEnsemble([TREE], 0.0).contributions([1, 1], n_features=3)
    assert phi == pytest.approx([1.0, 0.8, 0.0])
    assert bias == pytest.approx(2.2)
    assert bias + sum(phi) == pytest.approx(4.0)


def test_additive_over_trees():
    ens = TreeEnsemble([TREE, TREE], 0.5)
    phi, bias = ens.contributions([1, 1], 2)
    assert bias + sum(phi) == pytest.approx(ens.margin([1, 1]))


def test_float32_comparison_like_xgboost():
    # 5.7 ở float64 lớn hơn float32(5.7); xgboost so ở float32 nên x = 5.7 KHÔNG nhỏ hơn ngưỡng 5.7 → nhánh phải.
    tree = {'left': [1, -1, -1], 'right': [2, -1, -1], 'feature': [0, 0, 0], 'threshold': [5.7, 0, 0],
            'value': [0, -1, 1], 'cover': [2, 1, 1]}
    assert f32(5.7) != 5.7
    assert TreeEnsemble([tree], 0).margin([5.7]) == 1
    assert TreeEnsemble([tree], 0).margin([5.69]) == -1
