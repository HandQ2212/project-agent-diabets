"""Suy luận và giải thích cây gradient boosting bằng Python thuần — để API không cần cài xgboost.

Định dạng cây (trích từ JSON của xgboost lúc export, xem ml/risk/models.py):
    {'left': [...], 'right': [...], 'feature': [...], 'threshold': [...], 'value': [...], 'cover': [...]}
Nút lá có left = -1; `value` của lá là giá trị lá. Quy tắc tách giống xgboost: x < threshold → trái,
so sánh ở độ chính xác float32 (xgboost lưu đặc trưng và ngưỡng ở float32).

Giải thích: SHAP "path-dependent" (cùng định nghĩa TreeSHAP của xgboost `pred_contribs`). Kỳ vọng có điều kiện
E[f(x) | x_S] tính bằng cách: tại nút tách theo biến thuộc S thì đi theo x, ngược lại lấy trung bình hai nhánh theo
`cover`. Giá trị Shapley tính chính xác bằng duyệt mọi tập con các biến xuất hiện trong từng cây (cây nông → rất ít
biến/cây), rồi cộng qua các cây (Shapley có tính cộng).
"""
from __future__ import annotations

import struct
from functools import lru_cache
from itertools import combinations
from math import factorial


def f32(x: float) -> float:
    return struct.unpack('f', struct.pack('f', float(x)))[0]


class Tree:
    __slots__ = ('left', 'right', 'feature', 'threshold', 'value', 'cover', 'used')

    def __init__(self, spec: dict):
        self.left = spec['left']
        self.right = spec['right']
        self.feature = spec['feature']
        self.threshold = [f32(t) for t in spec['threshold']]
        self.value = spec['value']
        self.cover = spec['cover']
        self.used = tuple(sorted({self.feature[i] for i in range(len(self.left)) if self.left[i] != -1}))

    def predict(self, x: list[float]) -> float:
        node = 0
        while self.left[node] != -1:
            node = self.left[node] if x[self.feature[node]] < self.threshold[node] else self.right[node]
        return self.value[node]

    def expect(self, x: list[float], known: frozenset[int], node: int = 0) -> float:
        if self.left[node] == -1:
            return self.value[node]
        left_node, right_node = self.left[node], self.right[node]
        if self.feature[node] in known:
            return self.expect(x, known, left_node if x[self.feature[node]] < self.threshold[node] else right_node)
        cl, cr = self.cover[left_node], self.cover[right_node]
        return (cl * self.expect(x, known, left_node) + cr * self.expect(x, known, right_node)) / (cl + cr)


@lru_cache(maxsize=None)
def _weight(n: int, s: int) -> float:
    return factorial(s) * factorial(n - s - 1) / factorial(n)


class TreeEnsemble:
    def __init__(self, trees: list[dict], base_margin: float):
        self.trees = [Tree(t) for t in trees]
        self.base_margin = base_margin

    def margin(self, x: list[float]) -> float:
        x = [f32(v) for v in x]
        return self.base_margin + sum(t.predict(x) for t in self.trees)

    def contributions(self, x: list[float], n_features: int) -> tuple[list[float], float]:
        """(φ theo từng biến, bias) với Σφ + bias = margin(x)."""
        x = [f32(v) for v in x]
        phi = [0.0] * n_features
        bias = self.base_margin
        for t in self.trees:
            used = t.used
            n = len(used)
            cache: dict[frozenset[int], float] = {}

            def e(s: frozenset[int]) -> float:
                if s not in cache:
                    cache[s] = t.expect(x, s)
                return cache[s]

            bias += e(frozenset())
            for i in used:
                others = [j for j in used if j != i]
                for k in range(n):
                    for subset in combinations(others, k):
                        s = frozenset(subset)
                        phi[i] += _weight(n, k) * (e(s | {i}) - e(s))
        return phi, bias
