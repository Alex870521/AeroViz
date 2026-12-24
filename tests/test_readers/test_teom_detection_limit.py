"""TEOM near the detection limit: the sign tests run on the hour, not the row.

A single 6-minute FDMS reading a little below zero, or with PM_NV above
PM_Total, is noise and must be kept; an hour is rejected only when its mean is
beyond the adjustable bounds.
"""
import numpy as np
import pandas as pd
import pytest

from AeroViz.rawDataReader.script.TEOM import Reader


def _reader(**options):
    r = Reader.__new__(Reader)
    r.options = dict(options)
    return r


def _frame():
    idx = pd.date_range('2026-12-10 00:00', periods=30, freq='6min')   # three clock hours
    total = np.r_[
        # hour 0: noise around +0.5, several rows negative and NV > Total
        [1.8, -0.9, 2.1, -1.2, 0.4, 1.5, -0.6, 0.9, 0.3, 0.7],
        # hour 1: clearly below the floor
        [-3.0] * 10,
        # hour 2: total fine, but NV far above it on average
        [1.0] * 10,
    ]
    nv = np.r_[
        [0.9, 0.4, 1.2, -0.5, 0.8, 1.0, 0.2, 0.6, 0.7, 0.3],
        [-2.0] * 10,
        [4.5] * 10,
    ]
    return pd.DataFrame({'PM_Total': total, 'PM_NV': nv, 'noise': 0.002, 'status': 0}, index=idx)


def test_hourly_means_average_kept_rows_only():
    df = _frame()
    keep = pd.Series(True, index=df.index)
    keep.iloc[0] = False                       # a rejected row does not enter the mean
    means = _reader()._hourly_means(df, keep)
    assert means['PM_Total'].iloc[5] == pytest.approx(df['PM_Total'].iloc[1:10].mean())
    assert (means['PM_Total'].iloc[10:20] == -3.0).all()


def test_hour_rules_on_default_bounds():
    df = _frame()
    r = _reader()
    hourly = r._hourly_means(df, pd.Series(True, index=df.index))
    below = hourly['PM_Total'] < r.MIN_HOURLY_MC
    inconsistent = hourly['PM_NV'] > hourly['PM_Total'] + r.HOURLY_NV_TOLERANCE
    # hour 0 keeps every row although four are negative and three have NV > Total
    assert not below.iloc[:10].any() and not inconsistent.iloc[:10].any()
    assert below.iloc[10:20].all() and not below.iloc[20:].any()
    assert inconsistent.iloc[20:].all() and not inconsistent.iloc[10:20].any()


def test_lower_bound_is_adjustable():
    assert Reader.MIN_HOURLY_MC == -2.0
    assert 'min_hourly_mc' in Reader.OPTIONS and 'hourly_nv_tolerance' in Reader.OPTIONS


def test_volatile_fraction_only_where_it_is_a_fraction():
    df = _frame().iloc[:10]
    out = _reader()._process(df)
    vf = out['Volatile_Fraction']
    meaningful = (df['PM_Total'] > 0) & (df['PM_NV'] >= 0) & (df['PM_NV'] <= df['PM_Total'])
    assert vf[~meaningful].isna().all()
    assert vf[meaningful].between(0, 1).all() and vf[meaningful].notna().all()
