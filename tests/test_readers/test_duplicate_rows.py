"""Which row is kept when several files (or rows) hold the same time step.

The result must not depend on the order the file system lists a folder in, and
where the rows differ in kind the better one is kept: the TEOM unit whose
status is good, the longest Xact samples of an hour (averaged if several).
"""
from pathlib import Path

import pandas as pd
import pytest

from AeroViz import RawDataReader
from AeroViz.rawDataReader.options import QC, Output
from AeroViz.rawDataReader.script import OCEC, TEOM, Xact

BAD = 268435464      # Dryer A + a second bit, as the failing TP unit reported


def _xact_file(folder, name, rows):
    """rows: (time, minutes, sample type, Fe[, volume, Fe uncertainty, wind direction, alarm])."""
    head = ['TIME', 'PUMP START TIME', 'AT (C)', 'Fe 26 (ng/m3)', 'Fe Uncert (ng/m3)', 'VOLUME (L)',
            'WIND DIR (deg)', 'SAMPLE TIME (min)', 'ALARM', 'Sample Type']
    body = []
    for t, minutes, kind, fe, *more in rows:
        volume, sigma, wind, alarm = [*more, *(minutes * 16, 1, 90, 0)[len(more):]]
        body.append(f'{t},{t},25,{fe},{sigma},{volume},{wind},{minutes},{alarm},{kind},')
    (folder / name).write_text('\n'.join(['elements', ','.join(head), *body]) + '\n')


def _teom_file(folder, name, rows):
    """rows: (time, status, PM_Total)."""
    head = 'Time Stamp,tmoStatusCondition_0,tmoTEOMABaseMC_0,tmoTEOMAMC_0,tmoTEOMANoise_0'
    body = [f'{t},{status},{pm / 2},{pm},0.001' for t, status, pm in rows]
    (folder / name).write_text('\n'.join(['a', 'b', 'c', head, *body]) + '\n')


@pytest.fixture(params=['listed', 'reversed'])
def any_listing(request, monkeypatch):
    """Run the test with the folder listed in both orders."""
    glob = Path.glob

    def ordered(self, pattern, **kwargs):
        return iter(sorted(glob(self, pattern, **kwargs), reverse=request.param == 'reversed'))
    monkeypatch.setattr(Path, 'glob', ordered)


def _merged(module, folder):
    reader = module.Reader(folder, log=False)
    return reader._read_raw_files()[0]


def test_files_are_read_in_name_order(tmp_path, any_listing):
    for name in ('b.csv', 'c.CSV', 'a.csv'):
        (tmp_path / name).write_text('')
    names = [f.name for f in TEOM.Reader(tmp_path, log=False)._find_raw_files()]
    assert names == ['a.csv', 'b.csv', 'c.CSV']


def test_equal_rows_keep_the_first_file(tmp_path, any_listing):
    _teom_file(tmp_path, 'a.csv', [('03 - 09 - 2026 16:00:00', 0, 5.0), ('03 - 09 - 2026 16:06:00', 0, 6.0)])
    _teom_file(tmp_path, 'b.csv', [('03 - 09 - 2026 16:00:00', 0, 50.0), ('03 - 09 - 2026 16:06:00', 0, 60.0)])
    assert _merged(TEOM, tmp_path)['PM_Total'].tolist() == [5.0, 6.0]


def test_xact_keeps_the_60_minute_sample_across_files(tmp_path, any_listing):
    _xact_file(tmp_path, 'Sample_a.csv', [('03/25/2026 11:05:00', 5, 1, 500), ('03/25/2026 12:00:00', 60, 1, 120)])
    _xact_file(tmp_path, 'Sample_b.csv', [('03/25/2026 11:00:00', 60, 1, 100)])
    assert _merged(Xact, tmp_path)['Fe'].tolist() == [100, 120]


def test_xact_keeps_the_60_minute_sample_within_a_file(tmp_path):
    # the last 5-minute and the 60-minute sample carry the very same TIME
    _xact_file(tmp_path, 'Sample.csv', [
        ('02/26/2026 16:00:00', 5, 1, 400), ('02/26/2026 16:05:00', 5, 1, 500),
        ('02/26/2026 16:00:00', 60, 1, 100), ('02/26/2026 17:00:00', 60, 1, 120)])
    assert _merged(Xact, tmp_path)['Fe'].tolist() == [100, 120]


def test_xact_sample_belongs_to_the_hour_it_started_in(tmp_path, any_listing):
    # 10:40 was rounded to 11:00, 11:30 to 12:00 and 10:30 to 10:00
    _xact_file(tmp_path, 'a.csv', [('05/08/2025 10:40:00', 5, 1, 1195)])
    _xact_file(tmp_path, 'b.csv', [('05/08/2025 11:00:00', 60, 1, 390), ('05/08/2025 12:30:00', 30, 1, 50)])
    fe = _merged(Xact, tmp_path)['Fe']
    assert {f'{t:%H:%M}': v for t, v in fe.items()} == {'10:00': 1195, '11:00': 390, '12:00': 50}


def test_xact_same_length_samples_are_pooled_by_volume(tmp_path, any_listing):
    _xact_file(tmp_path, 'a.csv', [('06/29/2024 10:00:00', 30, 1, 100, 300, 4, 350)])
    _xact_file(tmp_path, 'b.csv', [('06/29/2024 10:30:00', 30, 1, 200, 100, 8, 10), ('06/29/2024 11:00:00', 30, 1, 7)])
    df = _merged(Xact, tmp_path)
    row = df.loc['2024-06-29 10:00']
    assert row['Fe'] == pytest.approx(125)                                   # (100*300 + 200*100) / 400
    assert row['Fe_uncert'] == pytest.approx(((4 * 300) ** 2 + (8 * 100) ** 2) ** 0.5 / 400)
    assert row['VOLUME'] == 400
    assert row['SAMPLE_TIME'] == 30                                          # still judged as 30-minute samples
    assert row['WIND_DIR'] > 350 or row['WIND_DIR'] < 10                     # not 265, the plain mean
    assert df.loc['2024-06-29 11:00', 'Fe'] == 7


def test_xact_a_run_of_short_samples_gives_hourly_rows(tmp_path):
    _xact_file(tmp_path, 'a.csv', [(f'06/28/2024 {h}:{m:02d}:00', 5, 1, 10 * h + m)
                                   for h in (18, 19) for m in range(0, 60, 5)])
    df = _merged(Xact, tmp_path)
    assert [f'{t:%H:%M}' for t in df.index] == ['18:00', '19:00']
    assert df['Fe'].tolist() == pytest.approx([207.5, 217.5])


def test_xact_pooled_hours_are_not_taken_for_calibration(tmp_path):
    # volumes whose weighted mean of 1.0 is 0.9999999999999999
    volumes = [82.31, 71.93, 70.57, 69.11, 70.03, 71.77, 68.39]
    _xact_file(tmp_path, 'a.csv', [(f'06/28/2024 {h}:{5 * i:02d}:00', 5, 1, 10 + i, v + h / 7)
                                   for h in range(10, 22) for i, v in enumerate(volumes)])
    raw, qc = Xact.Reader(tmp_path, log=False)._read_raw_files()
    assert len(raw) == 12 and (raw['SAMPLE_TYPE'] == 1).all() and (raw['SAMPLE_TIME'] == 5).all()
    assert not qc['QC_Flag'].str.contains('Calibration Mode').any()


def test_xact_hour_with_under_30_minutes_is_invalid(tmp_path):
    rows = [('05/08/2025 10:40:00', 5, 1, 1195)]                                                 # one test sample
    rows += [(f'05/08/2025 11:{m:02d}:00', 5, 1, 300) for m in range(0, 25, 5)]                  # 25 minutes
    rows += [(f'05/08/2025 12:{m:02d}:00', 5, 1, 300) for m in range(0, 30, 5)]                  # exactly 30
    rows += [('05/08/2025 13:00:00', 30, 1, 300), ('05/08/2025 14:00:00', 60, 1, 300)]
    rows += [('05/09/2025 00:30:00', 60, 1, 300, 484)]                                           # 29 min of air: kept
    _xact_file(tmp_path, 'a.csv', rows)
    raw, qc = Xact.Reader(tmp_path, log=False)._read_raw_files()
    short = qc.index[qc['QC_Flag'].str.contains('Short Sampling')]
    assert [f'{t:%H:%M}' for t in short] == ['10:00', '11:00']
    assert qc.loc[short, 'QC_Invalid'].all()
    assert raw.loc['2025-05-08 10:00', 'Fe'] == 1195                                             # still in the raw frame


def test_xact_minimum_sampled_minutes_is_adjustable(tmp_path):
    _xact_file(tmp_path, 'a.csv', [('05/08/2025 10:40:00', 5, 1, 1195), ('05/08/2025 11:00:00', 60, 1, 390)])
    kwargs = dict(start='2025-05-08 10:00', end='2025-05-08 11:00', log=False, output=Output(files=('main',)), cache='rebuild')
    assert RawDataReader('Xact', tmp_path, **kwargs)['Fe'].dropna().tolist() == [390]
    relaxed = QC(config={'Xact': {'thresholds': {'MIN_SAMPLED_MINUTES': 5}}})
    assert RawDataReader('Xact', tmp_path, qc=relaxed, **kwargs)['Fe'].dropna().tolist() == [1195, 390]


def test_xact_the_same_sample_in_two_files_counts_once(tmp_path, any_listing):
    _xact_file(tmp_path, 'a.csv', [('06/29/2024 10:00:00', 30, 1, 100, 480), ('06/29/2024 10:30:00', 30, 1, 200, 480)])
    _xact_file(tmp_path, 'b.csv', [('06/29/2024 10:30:00', 30, 1, 200, 480), ('06/29/2024 11:00:00', 30, 1, 7)])
    assert _merged(Xact, tmp_path)['Fe'].tolist() == [150, 7]


def test_xact_sample_with_an_instrument_error_is_not_pooled(tmp_path):
    _xact_file(tmp_path, 'a.csv', [('06/29/2024 10:00:00', 30, 1, 9999, 480, 1, 90, 110),
                                   ('06/29/2024 10:30:00', 30, 1, 200), ('06/29/2024 11:00:00', 30, 1, 7)])
    df = _merged(Xact, tmp_path)
    assert df['Fe'].tolist() == [200, 7] and df['ALARM'].tolist() == [0, 0]


def test_xact_short_sample_stays_when_it_is_the_only_one(tmp_path):
    _xact_file(tmp_path, 'Sample.csv', [('02/26/2026 16:00:00', 5, 1, 400), ('02/26/2026 17:00:00', 60, 1, 120)])
    assert _merged(Xact, tmp_path)['Fe'].tolist() == [400, 120]


def _ocec_file(folder, name, rows):
    """rows: (start, minutes, OC)."""
    head = ('Sample ID,OC ugC/m^3 (Thermal/Optical),EC ugC/m^3 (Thermal/Optical),OC by diff ugC (TC-OptEC),'
            'OptEC ugC/m^3,TC ugC/m^3,Start Date/Time,Sample Volume Local Condition Actual m^3,Sample Time minutes')
    body = [f'S1,{oc},0.5,{oc},0.5,{oc + 0.5},{t},{minutes * 0.008},{minutes}' for t, minutes, oc in rows]
    (folder / name).write_text('\n'.join(['title', 'date', 'version', head, *body]) + '\n')


def test_ocec_regular_sample_beats_a_short_test_run(tmp_path, any_listing):
    # FS 2024-09-19: 14:31 (3 min, OC 37) and 15:00 (30 min, OC 1.2) both round to 15:00
    _ocec_file(tmp_path, 'a_LCRes.csv', [('9/19/2024 2:31:02 PM', 3, 37.1)])
    _ocec_file(tmp_path, 'b_LCRes.csv', [('9/19/2024 3:00:01 PM', 30, 1.2), ('9/19/2024 4:00:01 PM', 30, 1.4)])
    assert _merged(OCEC, tmp_path)['Thermal_OC'].tolist() == [1.2, 1.4]


def test_ocec_regular_sample_beats_a_short_test_run_within_a_file(tmp_path):
    _ocec_file(tmp_path, 'a_LCRes.csv', [('9/19/2024 2:31:02 PM', 3, 37.1), ('9/19/2024 3:00:01 PM', 30, 1.2),
                                         ('9/19/2024 4:00:01 PM', 30, 1.4)])
    assert _merged(OCEC, tmp_path)['Thermal_OC'].tolist() == [1.2, 1.4]


def test_teom_good_status_beats_the_faulty_unit(tmp_path, any_listing):
    # same second at 16:00; one second apart (they meet on the 6-minute grid) at 16:06
    _teom_file(tmp_path, 'a_faulty.csv', [('03 - 09 - 2026 16:00:00', BAD, 41.0), ('03 - 09 - 2026 16:06:00', BAD, 42.0),
                                          ('03 - 09 - 2026 16:12:00', BAD, 43.0)])
    _teom_file(tmp_path, 'b_good.csv', [('03 - 09 - 2026 16:00:00', 0, 2.0), ('03 - 09 - 2026 16:06:01', 0, 3.0)])
    raw = _merged(TEOM, tmp_path)
    assert raw['PM_Total'].tolist() == [2.0, 3.0, 43.0]      # nothing better at 16:12: kept, QC judges it
    assert raw['status'].tolist() == [0, 0, BAD]


def test_teom_row_without_status_does_not_replace_a_judged_one():
    reader = TEOM.Reader.__new__(TEOM.Reader)
    rank = reader._row_rank(pd.DataFrame({'status': [0, BAD, None]}))
    assert rank.tolist() == [0, 1, 1]


def test_public_read_uses_the_preferred_rows(tmp_path, any_listing):
    _xact_file(tmp_path, 'Sample_a.csv', [('03/25/2026 11:05:00', 5, 1, 500)])
    _xact_file(tmp_path, 'Sample_b.csv', [('03/25/2026 11:00:00', 60, 1, 100), ('03/25/2026 12:00:00', 60, 1, 120)])
    df = RawDataReader('Xact', tmp_path, start='2026-03-25 11:00', end='2026-03-25 12:00', qc=False,
                       log=False, output=Output(files=('main',)))
    assert df['Fe'].dropna().tolist() == [100, 120]
