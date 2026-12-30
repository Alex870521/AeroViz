"""TEOM records that pass status, noise and the spike test but are not measurements.

Two were found from a user's report on TP 2026: zeros logged in both mass
channels after a restart, and the shelf the instrument's own averaging leaves
after one bad step, of which `Spike` cut only the two ramps.
"""
import numpy as np
import pandas as pd

from AeroViz.rawDataReader.core.qc import QualityControl
from AeroViz.rawDataReader.script.TEOM import Reader


def _reader():
    r = Reader.__new__(Reader)
    r.options = {}
    return r


def _frame(total):
    idx = pd.date_range('2026-07-09 20:00', periods=len(total), freq='6min')
    total = np.asarray(total, dtype=float)
    return pd.DataFrame({'PM_Total': total, 'PM_NV': total - 1.0}, index=idx)


def _held(df):
    spike = QualityControl().spike_detection(
        df[Reader.PM_COLUMNS], max_change_rate=3.0, min_abs_change=Reader.SPIKE_MIN_CHANGE)
    return spike, _reader()._held_steps(df, spike)


BASE = [8.2, 7.9, 7.7, 7.8, 7.6, 6.9, 6.2, 5.7, 3.5, 2.9]
TAIL = [6.5, 6.4, 6.4, 6.7, 6.5, 6.2, 5.6, 5.1, 5.3, 5.1]


def test_shelf_between_two_spike_runs_is_flagged():
    # TP 2026-07-09 21:30–22:42: up in three records, seven at ~299, down in three
    shelf = [298.9, 299.0, 299.4, 299.5, 299.2, 299.8, 300.5]
    df = _frame(BASE + [76.2, 223.7, 298.3] + shelf + [227.2, 80.4, 6.7] + TAIL)
    spike, held = _held(df)
    assert held.iloc[13:20].all() and held.sum() == 7
    assert not (spike & held).any()            # the ramps stay `Spike`, the flat part is `Held Step`


def test_downward_shelf_is_flagged():
    df = _frame(BASE + [-14.0, -27.0] + [-27.3] * 8 + [-8.0, 6.7] + TAIL)
    assert _held(df)[1].iloc[12:20].all()


def test_step_to_a_new_level_is_kept():
    # a front arrives and the level stays: off the level before, not the level after
    df = _frame(BASE + [20.0, 38.0, 52.0] + [52.0, 51.5, 52.4, 51.8, 52.2] + [58.5, 52.0] + [52.1] * 10)
    assert not _held(df)[1].any()


def test_long_episode_is_kept():
    # the same edges, but longer than the instrument can hold one bad step
    df = _frame(BASE + [40.0, 80.0, 120.0] + [120.0] * (Reader.HELD_STEP_MAX_ROWS + 1) + [80.0, 40.0, 6.7] + TAIL)
    assert not _held(df)[1].any()


def test_quiet_series_has_no_shelf():
    assert not _held(_frame(BASE + TAIL + BASE))[1].any()


def test_no_output_rows_are_rejected_and_small_values_kept(tmp_path):
    from AeroViz import RawDataReader
    idx = pd.date_range('2026-08-21 12:00', periods=40, freq='6min')
    rng = np.random.default_rng(0)
    total = np.r_[np.zeros(20), 4 + rng.normal(0, 0.4, 20)]
    nv = np.r_[np.zeros(20), 2 + rng.normal(0, 0.4, 20)]
    total[25], nv[26] = 0.0, 0.0               # one channel at zero is a reading, not a restart
    rows = pd.DataFrame({
        'time_stamp': idx.strftime('%d - %m - %Y %H:%M:%S'), 'tmoStatusCondition_0': 0,
        'tmoTEOMABaseMC_0': nv, 'tmoTEOMAMC_0': total,
        'tmoTEOMANoise_0': np.r_[np.zeros(20), np.full(20, 0.003)]})
    path = tmp_path / 'raw'
    path.mkdir()
    (path / 'teom_202608.csv').write_text('h1\nh2\n\n' + rows.to_csv(index=False))
    df = RawDataReader('TEOM', path, start='2026-08-21', end='2026-08-22', include='qc')
    df = df.loc[idx[0]:idx[-1]]
    assert df['PM_Total'].iloc[:20].isna().all()
    assert (df['QC_Code'].iloc[:20].astype(int) & 4).all()          # Invalid Value
    assert df['PM_Total'].iloc[20:].notna().all()
