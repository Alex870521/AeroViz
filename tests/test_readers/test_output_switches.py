"""`save_csv` — the `{prefix}.csv` output is optional.

The returned DataFrame is the product; the CSV next to it is a convenience that
pipelines reading the frame directly (or, for SMPS/APS, the dN/dS/dV + stats
sidecars) never use. For a year of 6-minute SMPS data that file is ~40 MB
rewritten on every run, so it must be possible to switch off — while the
default stays on for everyone who relies on it.
"""
import shutil

import pandas as pd
import pytest

from AeroViz import RawDataReader

FIXTURE, SCENARIO = 'AE33', 'normal'
START, END = '2025-03-01', '2025-03-31'


@pytest.fixture
def dataset(raw_data_path, tmp_path):
    src = raw_data_path / FIXTURE / SCENARIO
    if not src.exists() or not any(src.iterdir()):
        pytest.skip(f'{FIXTURE}/{SCENARIO} fixture not available')
    dst = tmp_path / 'data'
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns('*_outputs'))
    return dst


def _outputs(path):
    return path / f'{FIXTURE.lower()}_outputs'


def test_csv_written_by_default(dataset):
    RawDataReader(FIXTURE, dataset, start=START, end=END, reset=True, log=False)
    assert (_outputs(dataset) / f'output_{FIXTURE.lower()}.csv').is_file()


def test_save_csv_false_skips_the_file_but_not_the_frame(dataset):
    df = RawDataReader(FIXTURE, dataset, start=START, end=END, reset=True, log=False,
                       save_csv=False)
    assert not (_outputs(dataset) / f'output_{FIXTURE.lower()}.csv').exists()
    assert not df.empty                                   # the return value is untouched
    assert (_outputs(dataset) / 'report.json').is_file()  # other outputs unaffected


def test_report_records_the_aeroviz_version(dataset):
    # A report.json read on its own must say which AeroViz produced it.
    import json

    from AeroViz.rawDataReader.core.metadata import aeroviz_version
    RawDataReader(FIXTURE, dataset, start=START, end=END, reset=True, log=False)
    report = json.loads((_outputs(dataset) / 'report.json').read_text())
    assert report['aeroviz_version'] == aeroviz_version()
    assert report['aeroviz_version']


# --------------------------------------------------------------------------- #
# size_dist_outputs — which SMPS/APS sidecars are written
# --------------------------------------------------------------------------- #
@pytest.fixture
def smps_dataset(raw_data_path, tmp_path):
    src = raw_data_path / 'SMPS' / 'normal'
    if not src.exists() or not any(src.iterdir()):
        pytest.skip('SMPS/normal fixture not available')
    dst = tmp_path / 'smps'
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns('*_outputs'))
    return dst


def _smps(path, **kw):
    # The `normal` fixture is a short bench run that is all `Status Error`:
    # demote the rule so the bins survive and the frames are not empty.
    kw.setdefault('flag_severity', {'Status Error': 'warning'})
    return RawDataReader('SMPS', path, start='2025-02-01', end='2025-02-28', reset=True,
                         log=False, save_csv=False, **kw)


def _sidecars(path):
    out = path / 'smps_outputs'
    return sorted(p.name.replace('output_smps', '') for p in out.glob('output_smps_*.csv'))


def test_sidecars_by_default(smps_dataset):
    """Surface and volume are the number distribution times a constant: only when asked for."""
    _smps(smps_dataset)
    assert _sidecars(smps_dataset) == ['_dNdlogDp.csv', '_stats.csv']


def test_surface_and_volume_when_named(smps_dataset):
    _smps(smps_dataset, size_dist_outputs=('number', 'surface', 'volume', 'stats'))
    assert _sidecars(smps_dataset) == ['_dNdlogDp.csv', '_dSdlogDp.csv', '_dVdlogDp.csv', '_stats.csv']


def test_no_sidecars_without_qc(smps_dataset):
    """`qc=False` returns the raw frame; the product files are the QC'd read's."""
    df = _smps(smps_dataset, qc=False, flag_severity=None)
    assert not df.empty
    assert _sidecars(smps_dataset) == []
    fat = _smps(smps_dataset, qc=False, flag_severity=None, append_stats=True)
    assert 'total_num_all' in fat.columns          # appending them is still possible
    assert _sidecars(smps_dataset) == []


def test_number_and_stats_only(smps_dataset):
    df = _smps(smps_dataset, size_dist_outputs=('number', 'stats'))
    assert _sidecars(smps_dataset) == ['_dNdlogDp.csv', '_stats.csv']
    assert not df.empty                    # the returned dN/dlogDp is unaffected


def test_number_only_skips_the_stats_computation_too(smps_dataset):
    _smps(smps_dataset, size_dist_outputs=['number'])
    assert _sidecars(smps_dataset) == ['_dNdlogDp.csv']


def test_append_stats_still_works_without_writing_them(smps_dataset):
    df = _smps(smps_dataset, size_dist_outputs=('number',), append_stats=True)
    assert 'total_num_all' in df.columns   # computed for the frame …
    assert '_stats.csv' not in _sidecars(smps_dataset)   # … but not written


def test_unknown_output_name_is_rejected_early(smps_dataset):
    with pytest.raises(ValueError, match='size_dist_outputs'):
        _smps(smps_dataset, size_dist_outputs=('number', 'mass'))


# --------------------------------------------------------------------------- #
# what a read writes when nothing is asked for
# --------------------------------------------------------------------------- #

def _names(folder):
    return sorted(p.name for p in folder.iterdir() if p.suffix != '.log')


def test_default_files(dataset, tmp_path):
    """The native-resolution `_read_*` CSVs are a copy of the pkl cache: off unless asked for."""
    from AeroViz import Output
    out = tmp_path / 'default'
    RawDataReader(FIXTURE, dataset, start=START, end=END, cache='rebuild', log=False, output=Output(dir=out))
    low = FIXTURE.lower()
    assert _names(out) == sorted([f'_read_{low}_qc.pkl', f'_read_{low}_raw.pkl', f'output_{low}.csv', 'report.json'])

    for files in ('all', ('main', 'report', 'intermediate')):
        out = tmp_path / str(files)[:6].strip("('")
        RawDataReader(FIXTURE, dataset, start=START, end=END, cache='rebuild', log=False,
                      output=Output(dir=out, files=files))
        assert {f'_read_{low}_qc.csv', f'_read_{low}_raw.csv'} <= set(_names(out))


def test_size_distribution_main_csv_is_the_number_distribution(smps_dataset, tmp_path):
    """SMPS / APS used to write the same matrix twice, as `output_smps.csv` and
    `output_smps_dNdlogDp.csv`. There is one file now, under the second name,
    and 'main' and 'number' both mean it."""
    from AeroViz import Output, QC
    keep = QC(severity={'Status Error': 'warning'})

    def read(name, **output):
        out = tmp_path / name
        df = RawDataReader('SMPS', smps_dataset, start='2025-02-01', end='2025-02-28', mean_freq='1h',
                           cache='rebuild', log=False, qc=keep, output=Output(dir=out, **output))
        return df, [n for n in _names(out) if n.startswith('output_')]

    df, names = read('default')
    assert names == ['output_smps_dNdlogDp.csv', 'output_smps_stats.csv']
    assert read('all', files='all')[1] == ['output_smps_dNdlogDp.csv', 'output_smps_dSdlogDp.csv',
                                           'output_smps_dVdlogDp.csv', 'output_smps_stats.csv']
    main = pd.read_csv(tmp_path / 'default' / 'output_smps_dNdlogDp.csv', index_col=0, parse_dates=True)
    assert [float(c) for c in main.columns] == list(df.columns)        # a pure diameter matrix
    assert len(main) == len(df)
    stats = pd.read_csv(tmp_path / 'default' / 'output_smps_stats.csv', index_col=0, parse_dates=True)
    assert list(stats.columns[-2:]) == ['QC_Code', 'QC_Valid']         # the reasons sit with the statistics
    assert stats.index.equals(main.index)

    assert read('main', files=('main',))[1] == ['output_smps_dNdlogDp.csv']
    assert read('number', files=('number',))[1] == ['output_smps_dNdlogDp.csv']
    assert read('stats', files=('stats',))[1] == ['output_smps_stats.csv']
    assert read('prefix', prefix='nz', files=('main',))[1] == []       # named by the prefix …
    assert 'nz_dNdlogDp.csv' in _names(tmp_path / 'prefix')            # … with the same suffix
