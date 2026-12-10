"""Rates in report.json / df.attrs: where an hour counts as valid."""
import logging

import pandas as pd

from AeroViz.rawDataReader.core.report import calculate_rates


def test_an_hour_with_exactly_half_its_points_valid_counts():
    # Insufficient flags an hour below 50 %; an hour at exactly 50 % is not flagged,
    # so the rates must count it as valid too (the QA/QC manual: valid at ≥ 50 %).
    idx = pd.date_range('2026-01-01 00:00', periods=20, freq='6min')   # two hours
    raw = pd.DataFrame({'x': 1.0}, index=idx)
    valid = pd.Series([True] * 5 + [False] * 5      # hour 0: exactly half
                      + [True] * 4 + [False] * 6,   # hour 1: below half
                      index=idx)
    rates = calculate_rates(logging.getLogger('test'), raw, valid)
    assert rates['acquisition_rate'] == 100.0
    assert rates['yield_rate'] == 50.0
    assert rates['total_rate'] == 50.0
