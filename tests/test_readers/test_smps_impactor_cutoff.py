"""Bins above an impactor D50 that AIM zeroed become NaN; `Impactor Cutoff` says why.

Shape taken from NZ, 2026-12-11 12:30 onward: AIM `Impactor Type` 0.0508 cm,
D50 370.4 nm, every bin from 385.4 nm up exactly 0 in every scan, 371.8 nm and
below normal. High voltage, scan range and status unchanged, so no other rule
fired. Closed-form frames, no fixture data.
"""
import inspect

import numpy as np
import pandas as pd

from AeroViz.rawDataReader.core.qc_code import RULE_CATEGORY
from AeroViz.rawDataReader.script.SMPS import Reader as SMPSReader

DP = [11.8, 50.0, 100.0, 300.0, 371.8, 385.4, 461.4, 593.5]
CUT = SMPSReader.IMPACTOR_CUTOFF_COLUMN


def _frame(rows, d50):
    df = pd.DataFrame(rows, columns=DP, dtype=float,
                      index=pd.date_range('2026-12-11 12:30', periods=len(rows), freq='6min'))
    df['D50 (nm)'] = d50
    return df


def _blank(df):
    return SMPSReader._blank_above_impactor_d50(df, DP)


def test_nz_1211_bins_above_d50_become_nan():
    out = _blank(_frame([[29000, 9000, 4000, 600, 280, 0, 0, 0]], [370.416]))
    assert out[[385.4, 461.4, 593.5]].isna().all(axis=None)
    assert out[[11.8, 50.0, 100.0, 300.0, 371.8]].notna().all(axis=None)
    assert out[CUT].tolist() == [370.416]


def test_no_impactor_d50_1000_is_untouched():
    df = _frame([[29000, 9000, 4000, 600, 280, 0, 0, 0]], [1000.0])
    out = _blank(df)
    assert CUT not in out.columns
    assert out[593.5].tolist() == [0.0]


def test_misaligned_row_with_counts_above_d50_is_untouched():
    """NZ 2024-08-06: short rows put a bin value (~80 nm) in the D50 column. The
    bins above still carry counts, so it is not AIM's impactor signature."""
    df = _frame([[3000, 2000, 1500, 300, 50, 40, 20, 5]], [79.6])
    out = _blank(df)
    assert CUT not in out.columns
    assert out[DP].notna().all(axis=None)


def test_all_zero_scan_and_missing_d50_are_untouched():
    df = _frame([[0] * 8, [500, 400, 300, 200, 100, 0, 0, 0]], [370.4, np.nan])
    out = _blank(df)
    assert CUT not in out.columns
    assert (out[593.5] == 0).all()


def test_only_the_impactor_scans_of_a_mixed_frame_are_blanked():
    df = _frame([[100, 90, 80, 70, 60, 50, 40, 30],
                 [100, 90, 80, 70, 60, 0, 0, 0]], [1000.0, 370.4])
    out = _blank(df)
    assert out[593.5].tolist()[0] == 30
    assert np.isnan(out[593.5].tolist()[1])
    assert out[CUT].isna().tolist() == [True, False]


def test_no_d50_column_returns_frame_as_is():
    df = pd.DataFrame([[1.0] * len(DP)], columns=DP)
    assert _blank(df) is df


def test_rule_is_wired_into_qc_as_advisory_and_categorised():
    src = inspect.getsource(SMPSReader._QC)
    assert "name='Impactor Cutoff'" in src
    assert RULE_CATEGORY['Impactor Cutoff'] == 'Incomplete'
    assert '_blank_above_impactor_d50' in inspect.getsource(SMPSReader._raw_reader)


def test_rule_description_names_the_d50():
    df = _blank(_frame([[29000, 9000, 4000, 600, 280, 0, 0, 0]] * 2, [370.416, 370.41]))
    assert 'D50 370.4 nm' in SMPSReader._impactor_rule_description(df)
