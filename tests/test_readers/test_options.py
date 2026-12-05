"""``QC`` / ``Output`` / ``Cache`` / ``Log`` and the deprecated flat arguments.

The option objects and the old keywords are two spellings of one call. While
both exist, each old call must produce exactly what its new spelling does, warn
once, and say how to write itself; mixing the two forms of one thing is an
error rather than a guess about which wins.
"""
import dataclasses
import shutil
import warnings

import pandas as pd
import pytest

from AeroViz import Cache, Log, Output, QC, RawDataReader

START, END = '2025-03-01', '2025-03-31'  # AE33 fixture data sits on 2025-03-05


# ---- the objects ---------------------------------------------------------------

def test_objects_validate_when_built():
    with pytest.raises(ValueError, match='mian'):
        Output(files=('mian',))
    with pytest.raises(ValueError, match='split'):
        Output(split='week')
    with pytest.raises(ValueError, match='mode'):
        Cache(mode='fresh')
    with pytest.raises(ValueError, match='workers'):
        Cache(workers=0)
    with pytest.raises(ValueError, match="'error' or 'warning'"):
        QC(severity={'Spike': 'fatal'})
    with pytest.raises(ValueError, match='report_freq'):
        QC(report_freq='sometimes')
    with pytest.raises(TypeError):
        Output('out')                               # keyword-only: no silent positional meaning


def test_objects_are_frozen_and_copy_with_replace():
    out = Output(dir='a')
    with pytest.raises(dataclasses.FrozenInstanceError):
        out.dir = 'b'
    assert out.replace(split='month') == Output(dir='a', split='month') and out.split == 'none'


def test_repr_shows_only_what_differs_from_the_default():
    assert repr(Cache()) == 'Cache()'
    assert repr(Cache(mode='rebuild', workers=4)) == "Cache(mode='rebuild', workers=4)"


def test_round_trip_through_a_dict():
    for obj in (QC(severity={'Spike': 'warning'}, report_freq='MS'),
                Output(dir='o', split='year', files=('main', 'stats')),
                Cache(mode='incremental', dir='/scratch', workers=4, keep_pkl=False)):
        data = obj.to_dict()
        assert type(obj).from_dict({k: tuple(v) if isinstance(v, list) else v for k, v in data.items()}) == obj
    with pytest.raises(TypeError, match='unexpected'):
        Cache.from_dict({'mod': 'reuse'})


def test_shorthands():
    assert Output.coerce(None) == Output() and Output.coerce('o') == Output(dir='o')
    assert Output.coerce(False) == Output(files=()) and not Output.coerce(False).wants('main')
    assert Output.coerce({'split': 'month'}) == Output(split='month')
    assert Cache.coerce('rebuild') == Cache(mode='rebuild') and Cache.coerce(None) == Cache()
    assert QC.coerce(False) is None and QC.coerce(True) == QC()
    assert QC.coerce('qc.yaml') == QC(config='qc.yaml')
    assert QC.coerce({'severity': {'Spike': 'warning'}}) == QC(severity={'Spike': 'warning'})
    assert QC.coerce({'AE33': {'thresholds': {'MAX_BC': 1}}}) == QC(config={'AE33': {'thresholds': {'MAX_BC': 1}}})


def test_output_files():
    default = Output()
    assert default.wants('main') and default.wants('report') and default.size_dist_files == ('number', 'stats')
    assert not any(default.wants(n) for n in ('intermediate', 'surface', 'volume'))     # only when named
    out = Output(files=('main', 'stats'))
    assert out.wants('stats') and not out.wants('report') and out.size_dist_files == ('stats',)
    everything = Output(files='all')
    assert all(everything.wants(n) for n in ('main', 'report', 'intermediate', 'surface', 'volume', 'stats'))
    assert Output(files=('all',)) == everything and Output(files=('main', 'surface')).wants('surface')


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


def _deprecations(caught):
    return [w for w in caught if issubclass(w.category, DeprecationWarning)
            and str(w.message).startswith('RawDataReader:')]


def test_new_style_call_does_not_warn(ae33):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        _read(ae33, mean_freq='1h', cache='rebuild', output=Output(files=('main',)), qc=QC(), include=('qc',))
    assert _deprecations(caught) == []


def test_old_call_warns_once_and_spells_out_the_new_one(ae33):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        _read(ae33, reset=True, save_intermediate_csv=False, flag_severity={'Invalid AAE': 'warning'},
              keep_qc_flag=True)
    found = _deprecations(caught)
    assert len(found) == 1
    text = str(found[0].message)
    assert 'reset, save_intermediate_csv, flag_severity, keep_qc_flag' in text
    assert "cache=Cache(mode='rebuild')" in text
    assert "output=Output(files=('main', 'report'))" in text
    assert "qc=QC(severity={'Invalid AAE': 'warning'})" in text
    assert "include=('qc',)" in text
    assert found[0].filename == __file__                    # points at the caller


@pytest.mark.filterwarnings('ignore::DeprecationWarning')
def test_old_and_new_spellings_give_the_same_result(ae33, tmp_path):
    old = _read(ae33, mean_freq='1h', reset=True, save_pkl=False, save_intermediate_csv=False,
                output_dir=tmp_path / 'old', output_prefix='x', output_split='month',
                flag_severity={'Invalid AAE': 'warning'}, keep_qc_flag=True)
    new = _read(ae33, mean_freq='1h',
                cache=Cache(mode='rebuild', keep_pkl=False),
                output=Output(dir=tmp_path / 'new', prefix='x', split='month', files=('main', 'report')),
                qc=QC(severity={'Invalid AAE': 'warning'}), include=('qc',))
    pd.testing.assert_frame_equal(old, new)
    assert old.attrs['options']['qc'] == new.attrs['options']['qc']
    names = lambda folder: sorted(p.name for p in folder.iterdir() if p.suffix != '.log')   # noqa: E731
    assert names(tmp_path / 'old') == names(tmp_path / 'new')
    assert not any(n.endswith('.pkl') or n.startswith('_read_') for n in names(tmp_path / 'new'))


def test_both_spellings_of_one_thing_is_an_error(ae33):
    with pytest.raises(TypeError, match='either cache= or the deprecated reset'):
        _read(ae33, cache='rebuild', reset=True)
    with pytest.raises(TypeError, match='either output= or the deprecated save_csv'):
        _read(ae33, output='o', save_csv=False)
    with pytest.raises(TypeError, match='either include= or the deprecated keep_qc_flag'):
        _read(ae33, include='qc', keep_qc_flag=True)
    with pytest.raises(TypeError, match=r'either qc=QC\(\.\.\.\) or the deprecated flag_severity'):
        _read(ae33, qc=QC(), flag_severity={'Spike': 'warning'})


def test_output_false_writes_no_product(ae33, tmp_path):
    df = _read(ae33, cache=Cache(mode='rebuild', keep_pkl=False), output=Output(dir=tmp_path / 'o', files=()))
    assert len(df) and [p.name for p in (tmp_path / 'o').iterdir() if p.suffix != '.log'] == []


def test_include_validates_and_adds_columns(ae33):
    assert list(_read(ae33, cache='rebuild', include='qc').columns[-2:]) == ['QC_Code', 'QC_Valid']
    with pytest.raises(ValueError, match='include='):
        _read(ae33, include=('flags',))


def test_instrument_options_are_checked_per_instrument(ae33):
    with pytest.raises(ValueError, match='AE33 does not take'):
        _read(ae33, instrument_options={'size_range': (10, 500)})
    df = _read(ae33, cache='rebuild', instrument_options={'raw_freq': '1min'})
    assert df.attrs['raw_freq'] == '1min'
    assert df.attrs['options']['instrument_options'] == {'raw_freq': '1min'}


def test_qc_outliers_and_report_freq_through_the_object(ae33):
    window = [['2025-03-05 03:00', '2025-03-05 03:59']]
    df = _read(ae33, mean_freq='1h', cache='rebuild', qc=QC(outliers=window, report_freq='MS'), include='qc')
    assert df.loc['2025-03-05 03:00', 'QC_Code'] == 2048
    assert df.attrs['qc_freq'] == 'MS'


@pytest.mark.filterwarnings('ignore::DeprecationWarning')
def test_legacy_qc_frequency_string_still_means_a_report_period(ae33):
    df = _read(ae33, reset=True, qc='MS')
    assert df.attrs['qc_freq'] == 'MS' and df.attrs['options']['qc']['report_freq'] == 'MS'


def test_unknown_keyword_warns_instead_of_passing_silently(ae33):
    with pytest.warns(DeprecationWarning, match=r"unrecognised argument\(s\) \['mean_frq'\]"):
        _read(ae33, mean_frq='1h')


def test_options_are_recorded_in_attrs(ae33):
    df = _read(ae33, cache=Cache(mode='rebuild', workers=2), output=Output(split='month'))
    opts = df.attrs['options']
    assert opts['cache'] == {'mode': 'rebuild', 'dir': None, 'workers': 2, 'keep_pkl': True}
    assert opts['output']['split'] == 'month' and opts['qc']['severity'] is None and opts['include'] == []


# ---- Log: the console and the log file are two settings ------------------------

def test_log_object_and_its_shorthands():
    assert Log() == Log(console=True, level='INFO')
    assert Log.coerce(None) == Log.coerce(True) == Log()
    assert Log.coerce(False) == Log(console=False)
    assert Log.coerce('error') == Log(level='ERROR')            # level names are case-insensitive
    assert Log.coerce({'console': False, 'level': 'WARNING'}) == Log(console=False, level='WARNING')
    assert repr(Log(console=False)) == 'Log(console=False)'
    with pytest.raises(ValueError, match='level'):
        Log(level='LOUD')
    with pytest.raises(ValueError, match='console'):
        Log(console='no')
    with pytest.raises(TypeError, match='log='):
        Log.coerce(3)


def test_console_and_log_level_are_independent(ae33, tmp_path, capsys):
    """What `quiet` + `log_level` could say, and the one thing a single switch
    could not: nothing on screen, errors only in the file."""
    def run(name, log):
        out = tmp_path / name
        RawDataReader('AE33', ae33, start=START, end=END, cache=Cache(mode='rebuild', keep_pkl=False),
                      output=Output(dir=out), log=log)
        return capsys.readouterr().out, (out / 'AE33.log').read_text()

    screen, file = run('silent', Log(console=False, level='ERROR'))
    assert screen == '' and 'QC Summary' not in file

    screen, file = run('file_only', False)                      # no console, the file keeps everything
    assert screen == '' and 'QC Summary' in file

    screen, file = run('screen_only', 'ERROR')                  # console on, the file keeps errors
    assert 'AE33' in screen and 'QC Summary' not in file


def test_quiet_and_log_level_are_deprecated_spellings_of_log(ae33):
    with pytest.warns(DeprecationWarning, match=r"quiet, log_level will be removed.*log=Log\(console=False, level='ERROR'\)"):
        df = RawDataReader('AE33', ae33, start=START, end=END, quiet=True, log_level='ERROR')
    assert df.attrs['options']['log'] == {'console': False, 'level': 'ERROR'}
    with pytest.raises(TypeError, match='either log= or the deprecated quiet'):
        RawDataReader('AE33', ae33, quiet=True, log=False)


def test_a_reader_built_directly_takes_log_too(ae33):
    from AeroViz.rawDataReader.script.AE33 import Reader
    assert Reader(ae33, log=False).quiet is True
    assert Reader(ae33, quiet=True).log == Log(console=False)   # the old keyword still resolves
    assert Reader(ae33).log == Log()
