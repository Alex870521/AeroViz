"""OCEC and BAM1020 `Spike`: only a single sample that jumps away and back is invalid."""
import numpy as np
import pandas as pd
import pytest

from AeroViz.rawDataReader.core.qc import QualityControl
from AeroViz.rawDataReader.script import BAM1020
from AeroViz.rawDataReader.script.OCEC import Reader


def _mask(oc, ec=None, **kw):
    index = pd.date_range('2024-05-01', periods=len(oc), freq='h')
    df = pd.DataFrame({'OC': oc, 'EC': ec or [1.0] * len(oc)}, index=index, dtype=float)
    return QualityControl().isolated_spike_detection(df, min_change={'OC': 5, 'EC': 3}, **kw).tolist()


@pytest.mark.parametrize('oc, expected', [
    ([4, 4, 14, 4, 4], [0, 0, 1, 0, 0]),  # one sample up and back
    ([14, 14, 4, 14, 14], [0, 0, 1, 0, 0]),  # one sample down and back
    ([4, 4, 14, 14, 4], [0, 0, 0, 0, 0]),  # an episode of two hours
    ([4, 9, 14, 20, 26], [0, 0, 0, 0, 0]),  # a steady rise
    ([4, 4, 8.5, 4, 4], [0, 0, 0, 0, 0]),  # doubles, but by less than 5
    ([14, 14, 21, 14, 14], [0, 0, 0, 0, 0]),  # more than 5, but not double
    ([14, 4, 4, 4, 14], [0, 0, 0, 0, 0]),  # nothing to compare the ends with
])
def test_only_an_isolated_sample_is_a_spike(oc, expected):
    assert _mask(oc) == [bool(v) for v in expected]


def test_each_column_has_its_own_limit():
    assert _mask([4] * 3, ec=[1, 4.5, 1]) == [False, True, False]
    assert _mask([4, 8.5, 4]) == [False] * 3


def test_neighbours_are_looked_for_across_a_short_gap():
    assert _mask([4, np.nan, np.nan, 14, 4])[3]
    assert not _mask([4, np.nan, np.nan, np.nan, 14, 4])[4]


def test_one_absurd_value_neither_disables_the_rule_nor_flags_its_neighbours(tmp_path):
    index = pd.date_range('2024-05-01', periods=48, freq='h')
    df = pd.DataFrame(2.0, index=index, columns=Reader.OUTPUT_COLUMNS)
    df.loc[index[5], 'Thermal_OC'] = -1.8e7
    df.loc[index[20], 'Thermal_OC'] = 14
    (tmp_path / 'x_LCRes.csv').write_text('')
    flags = Reader(tmp_path, log=False)._QC(df)['QC_Flag']
    assert 'Invalid Carbon' in flags.iloc[5] and 'Spike' not in flags.iloc[5]
    assert flags.iloc[20] == 'Spike'
    assert (flags.drop(index[[5, 20]]) == 'Valid').all()


def test_bam1020_keeps_real_changes(tmp_path):
    index = pd.date_range('2024-03-16', periods=12, freq='h')
    df = pd.DataFrame({'Conc': [26, 18, 27, 41, 40, 54, 76, 70, 20, 21, 65, 22.0]}, index=index)
    (tmp_path / 'x.csv').write_text('')
    flags = BAM1020.Reader(tmp_path, log=False)._QC(df)['QC_Flag']
    assert flags[flags == 'Spike'].index.tolist() == [index[10]]
    assert (flags.drop(index[10]) == 'Valid').all()
