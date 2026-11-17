"""Chia tập theo đối tượng (người bệnh) để chống rò rỉ dữ liệu.

Mỗi người chỉ nằm trong đúng một tập. Phân tầng theo nhãn sự kiện để tỷ lệ ca mắc (rất hiếm) giữ đều giữa các tập.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold, train_test_split


def split_by_subject(df: pd.DataFrame, subject_col: str, stratify_col: str, test_size: float,
                     seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tách train/test theo `subject_col`; mọi dòng của một người đi cùng nhau."""
    subjects = df.groupby(subject_col)[stratify_col].max()   # người có sự kiện ở bất kỳ dòng nào = 1
    train_ids, test_ids = train_test_split(subjects.index.to_numpy(), test_size=test_size, random_state=seed,
                                           stratify=subjects.to_numpy())
    train = df[df[subject_col].isin(train_ids)].reset_index(drop=True)
    test = df[df[subject_col].isin(test_ids)].reset_index(drop=True)
    assert not set(train[subject_col]) & set(test[subject_col]), 'rò rỉ: một người nằm ở cả hai tập'
    return train, test


def subject_folds(df: pd.DataFrame, subject_col: str, stratify_col: str, n_splits: int,
                  seed: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """K-fold phân tầng theo người; trả về chỉ số dòng (train_idx, valid_idx) của `df`."""
    subjects = df.groupby(subject_col)[stratify_col].max()
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    folds = []
    ids = subjects.index.to_numpy()
    for tr, va in skf.split(ids, subjects.to_numpy()):
        tr_mask = df[subject_col].isin(ids[tr]).to_numpy()
        folds.append((np.flatnonzero(tr_mask), np.flatnonzero(~tr_mask)))
    return folds
