"""``QC_Code`` / ``QC_Valid`` — the QC columns of the output product.

A NaN in the output can mean "the instrument recorded nothing" or "a QC rule
rejected what it recorded". Two numeric columns next to the data tell them
apart: a bit mask on one table shared by every instrument, and the share of the
row that survived.
"""
import ast
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import AeroViz
from AeroViz import QC, Cache, Output, RawDataReader, decode_qc, psd_stats
from AeroViz.rawDataReader.core.qc_code import (
    QC_CODES, RULE_CATEGORY, native_code, output_qc, rule_code)

START, END = '2025-03-01', '2025-03-31'  # AE33 fixture data sits on 2025-03-05


# ---- the table ---------------------------------------------------------------

def test_code_values_are_a_frozen_contract():
    """Files already written decode by these numbers. Add bits; never change one."""
    assert QC_CODES == {
        'No Data': 1, 'Status Error': 2, 'Invalid Value': 4, 'Above Range': 8,
        'Below Detection': 16, 'Spike': 32, 'Inconsistent': 64, 'Incomplete': 128,
        'Insufficient': 256, 'Diagnostic': 512, 'Calibration': 1024, 'Operator Outage': 2048,
    }


def _rule_names_in_readers() -> set[str]:
    """Every rule name a reader can raise: ``QCRule(name=...)`` and the third
    argument of ``update_qc_flag(df, mask, 'Name')``."""
    names = set()
    scripts = Path(AeroViz.__file__).parent / 'rawDataReader' / 'script'
    for file in scripts.glob('*.py'):
        for node in ast.walk(ast.parse(file.read_text(encoding='utf-8'))):
            if not isinstance(node, ast.Call):
                continue
            called = getattr(node.func, 'id', None) or getattr(node.func, 'attr', None)
            found = None
            if called == 'QCRule':
                found = next((k.value for k in node.keywords if k.arg == 'name'), None)
                found = found or (node.args[0] if node.args else None)
            elif called == 'update_qc_flag':
                found = next((k.value for k in node.keywords if k.arg == 'flag_name'), None)
                found = found or (node.args[2] if len(node.args) > 2 else None)
            if isinstance(found, ast.Constant) and isinstance(found.value, str):
                names.add(found.value)
    return names


def test_every_reader_rule_has_a_category():
    names = _rule_names_in_readers()
    assert len(names) > 25                      # the scan found the readers' rules
    assert names - set(RULE_CATEGORY) == set()
    assert set(RULE_CATEGORY.values()) <= set(QC_CODES)


def test_decode_qc():
    assert decode_qc(0) == 'Valid'
    assert decode_qc(1) == 'No Data'
    assert decode_qc(6) == 'Status Error, Invalid Value'
    assert decode_qc(4096 | 2) == 'Status Error, Bit 12'
    assert decode_qc(pd.Series([0, 68])).tolist() == ['Valid', 'Invalid Value, Inconsistent']


# ---- native and averaged codes -------------------------------------------------

def _frame(flags, has_values):
    index = pd.date_range('2024-01-01', periods=len(flags), freq='1min')
    return (pd.Series(flags, index=index, dtype=object), pd.Series(has_values, index=index))


def test_empty_row_is_no_data_whatever_was_flagged():
    flag, has = _frame(['Valid', 'Status Error', 'No Data', np.nan, 'Status Error', 'Status Error, Invalid BC'],
                       [True, True, False, False, False, True])
    assert native_code(flag, has).tolist() == [0, 2, 1, 1, 1, 6]


def test_operator_window_is_not_reported_as_a_gap():
    flag, has = _frame([np.nan, np.nan, 'Valid'], [False, False, True])
    outage = pd.Series([True, False, False], index=flag.index)
    assert native_code(flag, has, outage=outage).tolist() == [2048, 1, 0]


def test_unclassified_rule_reports_as_diagnostic():
    assert rule_code('Some Future Rule') == QC_CODES['Diagnostic']
    assert rule_code('Valid') == 0


def test_averaging_ors_the_codes_and_averages_validity():
    flags = ['Valid'] * 60 + ['Status Error'] * 45 + ['Valid'] * 15 + ['Valid'] * 60
    has = [True] * 120 + [False] * 60
    flag, has = _frame(flags, has)
    code = native_code(flag, has)
    kept = has & (flag == 'Valid')
    index = pd.date_range('2024-01-01', periods=4, freq='1h')   # 4th hour: no rows at all
    out = output_qc(code, kept, index, '1h')
    assert out['QC_Code'].tolist() == [0, 2, 1, 1]
    assert out['QC_Valid'].tolist() == [1.0, 0.25, 0.0, 0.0]
    assert out['QC_Code'].dtype == 'int64'


def test_no_flag_record_gives_no_columns():
    assert native_code(None, pd.Series([True])) is None
    assert output_qc(None, pd.Series([True]), pd.RangeIndex(1), None) is None


# ---- through the reader --------------------------------------------------------

@pytest.fixture
def ae33(raw_data_path, tmp_path):
    src = raw_data_path / 'AE33' / 'normal'
    if not src.exists() or not any(src.iterdir()):
        pytest.skip('AE33/normal fixture not available')
    dst = tmp_path / 'NZ_AE33'
    shutil.copytree(src, dst)
    return dst


def _read(path, **kwargs):
    return RawDataReader('AE33', path, start=START, end=END, log=False, **kwargs)


def test_returned_frame_has_no_qc_columns_by_default_and_csv_carries_them(ae33):
    df = _read(ae33, reset=True, mean_freq='1h')
    assert not {'QC_Code', 'QC_Valid', 'QC_Flag'} & set(df.columns)

    csv = pd.read_csv(ae33 / 'ae33_outputs' / 'output_ae33.csv', index_col=0, parse_dates=True)
    assert list(csv.columns[-2:]) == ['QC_Code', 'QC_Valid']
    assert list(csv.columns[:-2]) == [str(c) for c in df.columns]
    assert all(pd.api.types.is_numeric_dtype(t) for t in csv.dtypes)   # nothing to trip arithmetic
    assert pd.api.types.is_integer_dtype(csv['QC_Code']) and csv['QC_Valid'].between(0, 1).all()


def test_keep_qc_flag_separates_padding_from_rejected_rows(ae33):
    df = _read(ae33, reset=True, keep_qc_flag=True, save_intermediate_csv=True)
    code, valid = df['QC_Code'], df['QC_Valid']
    data = df.drop(columns=['QC_Code', 'QC_Valid'])
    assert list(df.columns[-2:]) == ['QC_Code', 'QC_Valid'] and df.attrs['instrument'] == 'AE33'

    empty = data.isna().all(axis=1)
    raw = pd.read_csv(ae33 / 'ae33_outputs' / '_read_ae33_qc.csv', index_col=0, parse_dates=True)
    padding = (df.index < raw.index.min()) | (df.index > raw.index.max())
    assert padding.any() and (code[padding] == 1).all()
    # A row either holds values (QC_Valid 1) or says why not; never both.
    assert (valid[~empty] == 1).all() and (valid[empty] == 0).all()
    assert (code[empty] != 0).all() and (code[~empty] & 1 == 0).all()
    rejected = empty & (code != 1)
    assert rejected.any() and raw.loc[code.index[rejected], 'QC_Invalid'].all()


def test_attrs_explain_the_codes(ae33):
    df = _read(ae33, reset=True)
    table = {row['name']: row['code'] for row in df.attrs['qc_codes']}
    assert table == {'Valid': 0, **QC_CODES}
    rules = {row['rule']: row for row in df.attrs['qc_rules']}
    assert rules['Invalid BC']['category'] == 'Invalid Value' and rules['Invalid BC']['code'] == 4
    assert rules['Valid']['category'] is None and rules['Valid']['code'] is None


def test_operator_outage_through_the_reader(ae33):
    window = [['2025-03-05 03:00', '2025-03-05 03:59']]
    df = _read(ae33, reset=True, mean_freq='1h', keep_qc_flag=True, qc_config={'AE33': {'outliers': window}})
    hour = df.loc['2025-03-05 03:00']
    assert hour['QC_Code'] == QC_CODES['Operator Outage'] and hour['QC_Valid'] == 0


def test_keep_qc_flag_is_ignored_without_qc(ae33):
    assert 'QC_Code' not in _read(ae33, reset=True, qc=False, keep_qc_flag=True).columns


def test_qc_rules_survive_a_cache_hit(ae33):
    fresh = _read(ae33, reset=True)
    hit = _read(ae33, reset=False, keep_qc_flag=True)
    assert fresh.attrs['qc_rules']
    assert hit.attrs['qc_rules'] == fresh.attrs['qc_rules']
    assert (hit['QC_Code'] > 1).any()


def test_size_functions_ignore_the_qc_columns():
    dp = [11.8, 20.0, 50.0, 100.0, 200.0, 400.0]
    index = pd.date_range('2024-01-01', periods=3, freq='1h')
    psd = pd.DataFrame(np.random.default_rng(0).uniform(100, 1000, (3, len(dp))), index=index, columns=dp)
    flagged = psd.assign(QC_Code=[0, 1, 2], QC_Valid=[1.0, 0.0, 0.25])
    pd.testing.assert_frame_equal(psd_stats(flagged)['other'], psd_stats(psd)['other'])


# ---- the other files a user reads on their own ---------------------------------

@pytest.mark.parametrize('instrument, extra', [('SMPS', ()), ('APS', ())])
def test_stats_files_carry_the_qc_columns(raw_data_path, tmp_path, instrument, extra):
    """`_stats.csv` is where a size-distribution read says why a row is empty.
    The distribution files, `_dNdlogDp.csv` (the main CSV) included, stay pure
    diameter matrices on the same rows."""
    src = raw_data_path / instrument / 'normal'
    if not src.exists() or not any(src.iterdir()):
        pytest.skip(f'{instrument}/normal fixture not available')
    data = tmp_path / f'NZ_{instrument}'
    shutil.copytree(src, data, ignore=shutil.ignore_patterns('*_outputs'))
    out = tmp_path / 'out'
    # The SMPS fixtures are all Status Error: demote the rule so there is
    # something to summarise.
    RawDataReader(instrument, data, mean_freq='1h', log=False, cache=Cache(mode='rebuild', keep_pkl=False),
                  qc=QC(severity={'Status Error': 'warning'}),
                  output=Output(dir=out, files=('number', 'surface', 'stats', *extra)))   # 'number' = the main CSV

    prefix = f'output_{instrument.lower()}'
    assert not (out / f'{prefix}.csv').exists()                 # one file, not two copies
    for name in ('stats', *extra):
        table = pd.read_csv(out / f'{prefix}_{name}.csv', index_col=0, parse_dates=True)
        assert list(table.columns[-2:]) == ['QC_Code', 'QC_Valid']
        assert table['QC_Code'].notna().all() and table['QC_Valid'].between(0, 1).all()
    for name in ('dNdlogDp', 'dSdlogDp'):
        matrix = pd.read_csv(out / f'{prefix}_{name}.csv', index_col=0, parse_dates=True)
        assert all(float(c) > 0 for c in matrix.columns)        # every column is a diameter
        assert matrix.index.equals(table.index)                 # row for row with the QC columns


def test_no_stats_file_without_qc(raw_data_path, tmp_path):
    src = raw_data_path / 'SMPS' / 'normal'
    if not src.exists() or not any(src.iterdir()):
        pytest.skip('SMPS/normal fixture not available')
    data = tmp_path / 'NZ_SMPS'
    shutil.copytree(src, data, ignore=shutil.ignore_patterns('*_outputs'))
    RawDataReader('SMPS', data, qc=False, log=False, cache=Cache(mode='rebuild', keep_pkl=False),
                  output=Output(dir=tmp_path / 'out', files=('stats',)))
    assert not (tmp_path / 'out' / 'output_smps_stats.csv').exists()


def test_sidecars_are_written_when_qc_rejects_everything(raw_data_path, tmp_path):
    """Every SMPS fixture scan is a Status Error. The files still appear, with
    empty rows and the reason, instead of being left out (or left stale)."""
    src = raw_data_path / 'SMPS' / 'normal'
    if not src.exists() or not any(src.iterdir()):
        pytest.skip('SMPS/normal fixture not available')
    data = tmp_path / 'NZ_SMPS'
    shutil.copytree(src, data, ignore=shutil.ignore_patterns('*_outputs'))
    out = tmp_path / 'out'
    df = RawDataReader('SMPS', data, mean_freq='1h', log=False, output=Output(dir=out, files='all'),
                       cache=Cache(mode='rebuild', keep_pkl=False))
    assert not df.notna().any().any()                       # nothing survived

    stats = pd.read_csv(out / 'output_smps_stats.csv', index_col=0, parse_dates=True)
    assert len(stats) == len(df)
    assert stats.drop(columns=['QC_Code', 'QC_Valid']).isna().all().all()
    assert (stats['QC_Code'] & 2).all() and (stats['QC_Valid'] == 0).all()      # 2 = Status Error
    for name in ('dNdlogDp', 'dSdlogDp', 'dVdlogDp'):
        matrix = pd.read_csv(out / f'output_smps_{name}.csv', index_col=0, parse_dates=True)
        assert len(matrix) == len(df) and matrix.isna().all().all()


def test_append_summarises_the_whole_cache_not_only_the_new_files(raw_data_path, tmp_path):
    """`cache='append'` re-reads the folder and merges it into the pickle: the
    rule counts have to cover the merged frame, like a rebuild over both days."""
    first, second = (raw_data_path / 'AE33' / name for name in ('status_errors', 'normal'))
    if not (first.exists() and second.exists()):
        pytest.skip('AE33 fixtures not available')

    def copy(src, dst):
        dst.mkdir(exist_ok=True)
        for f in src.glob('*.dat'):
            shutil.copy(f, dst / f.name)

    def rules(df):
        return {r['rule']: r['count'] for r in df.attrs['qc_rules']}

    both = tmp_path / 'both' / 'NZ_AE33'
    both.parent.mkdir()
    copy(first, both), copy(second, both)
    expected = rules(RawDataReader('AE33', both, log=False, cache='rebuild', output=False))

    grown = tmp_path / 'grown' / 'NZ_AE33'
    grown.parent.mkdir()
    copy(first, grown)
    day_one = rules(RawDataReader('AE33', grown, log=False, cache='rebuild',
                                  output=Output(files=())))
    for f in grown.glob('*.dat'):
        f.unlink()
    copy(second, grown)
    appended = RawDataReader('AE33', grown, log=False, cache='append', output=Output(files=()))

    assert rules(appended) == expected
    assert rules(appended)['Usable'] > day_one['Usable']
    assert rules(RawDataReader('AE33', grown, log=False, output=Output(files=()))) == expected   # and it is cached


def test_docs_table_lists_every_code_and_rule():
    """docs/api/QualityControl.md is the one place the whole table is printed."""
    from pathlib import Path

    from AeroViz.rawDataReader.core.qc_code import QC_CODES, RULE_CATEGORY

    page = Path(__file__).parents[2] / 'docs' / 'api' / 'QualityControl.md'
    if not page.exists():
        pytest.skip('docs are not part of this checkout')
    rows = {line.split('|')[2].strip(): line for line in page.read_text(encoding='utf-8').splitlines()
            if line.startswith('| ') and line.split('|')[1].strip().isdigit()}
    for name, bit in QC_CODES.items():
        assert name in rows and rows[name].split('|')[1].strip() == str(bit), name
    for rule, category in RULE_CATEGORY.items():
        assert rule == category or f'`{rule}`' in rows[category], rule


def test_qc_recent_covers_the_last_hours_of_recorded_data(ae33):
    """`qc_rules` spans the whole read (often a year); a monitor asking why the
    latest hours are empty needs the rules that fired *then*. The window ends at
    the last recorded row, not at the padding the frame is filled out with."""
    df = _read(ae33, reset=True, keep_qc_flag=True)
    recent = df.attrs['qc_recent']
    assert recent['hours'] == 3
    end = pd.Timestamp(recent['end'])
    assert end == df.attrs['coverage_end']                      # not 2025-03-31 padding
    assert pd.Timestamp(recent['start']) == end - pd.Timedelta(hours=3)

    window = df.loc[(df.index > pd.Timestamp(recent['start'])) & (df.index <= end)]
    assert recent['rows'] == len(window)
    rules = {row['rule']: row for row in recent['rules']}
    invalid_value = int(((window['QC_Code'] & 4) > 0).sum())
    fired = sum(r['count'] for r in recent['rules'] if r['code'] == 4)
    assert (fired > 0) == (invalid_value > 0)
    assert rules['Valid']['count'] == int((window['QC_Code'] == 0).sum())
    assert {'rule', 'count', 'percentage', 'severity', 'code', 'description'} <= set(recent['rules'][0])


def test_qc_recent_survives_a_cache_hit(ae33):
    fresh = _read(ae33, reset=True)
    hit = _read(ae33, reset=False)
    assert hit.attrs['qc_recent'] == fresh.attrs['qc_recent']


def test_qc_recent_is_none_without_qc(ae33):
    assert 'qc_recent' not in _read(ae33, reset=True, qc=False).attrs
