"""Regressions for four reader faults found while documenting the QC flows:
which AE33 / AE43 files are picked up, the EPA `Negative` rule on air
temperature, the Xact sample time on a cached read, and what the SMPS counter
limit accepts."""
import shutil
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from AeroViz import RawDataReader, inventory
from AeroViz.rawDataReader.config.supported_instruments import is_side_file
from AeroViz.rawDataReader.core.qc_config import apply_qc_config
from AeroViz.rawDataReader.script import EPA, SMPS, Xact

FIXTURES = Path(__file__).parent.parent / 'fixtures' / 'raw_data'


# --------------------------------------------------------------------------- #
# AE33 / AE43: the glob used to drop any file starting with S, T, C, F or V
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize('name,side', [
    ('AE33_AE33-S05-00503_20250305.dat', False),
    ('Site_AE33_AE33-S05-00503_20250305.dat', False),   # starts with S
    ('Tower_AE33_20250305.dat', False),                 # starts with T
    ('ST_AE33-S05-00503_20250305.dat', True),
    ('CT_AE33-S05-00503_20250305.dat', True),
    ('FV_AE33-S05-00503_20250305.dat', True),
    ('AE33_log_AE33-S05-00503_20250305.dat', True),
    ('ae33_LOG_ae33-s05-00503_20250305.DAT', True),
])
def test_ae33_side_files_are_named_not_guessed(name, side):
    assert is_side_file(name, 'AE33') is side


def test_ae33_reads_a_file_whose_name_starts_with_s(tmp_path):
    src = FIXTURES / 'AE33' / 'normal' / 'AE33_AE33-S05-00503_20250305.dat'
    folder = tmp_path / 'AE33'
    folder.mkdir()
    shutil.copy(src, folder / 'Site_AE33_AE33-S05-00503_20250305.dat')
    (folder / 'ST_AE33-S05-00503_20250305.dat').write_text('setup dump, not data\n')
    (folder / 'AE33_log_AE33-S05-00503_20250305.dat').write_text('log, not data\n')

    df = RawDataReader('AE33', folder, start=datetime(2025, 3, 5), end=datetime(2025, 3, 5, 23, 59), log=False)

    assert df.attrs['n_files'] == 1
    assert df['BC6'].notna().any()
    matched = inventory('AE33', folder).set_index('file')['matched']
    assert matched['Site_AE33_AE33-S05-00503_20250305.dat']
    assert not matched['ST_AE33-S05-00503_20250305.dat']
    assert not matched['AE33_log_AE33-S05-00503_20250305.dat']


# --------------------------------------------------------------------------- #
# EPA: a sub-zero temperature is a reading, not a fault
# --------------------------------------------------------------------------- #
def _epa_folder(tmp_path, text):
    folder = tmp_path / 'EPA'
    folder.mkdir()
    (folder / 'hourly.csv').write_bytes(text.encode('big5'))
    return folder


def test_epa_negative_rule_leaves_air_temperature_alone(tmp_path):
    folder = _epa_folder(tmp_path, (
        '日期,測站,SO2,AMB_TEMP\n'
        '2025-01-01 00:00,甲,1.0,-2.5\n'
        '2025-01-01 01:00,甲,-1.0,3.0\n'
        '2025-01-01 02:00,甲,2.0,4.0\n'))

    df = RawDataReader('EPA', folder, start=datetime(2025, 1, 1), end=datetime(2025, 1, 1, 2), log=False)

    assert df.loc['2025-01-01 00:00', 'SO2'] == 1.0, 'kept: only the temperature is below zero'
    assert df.loc['2025-01-01 00:00', 'AT'] == -2.5
    assert pd.isna(df.loc['2025-01-01 01:00', 'SO2']), 'a negative concentration still blanks the row'


def test_epa_reads_a_file_without_the_station_column(tmp_path):
    folder = _epa_folder(tmp_path, '日期,SO2\n2025-01-01 00:00,1.0\n')
    reader = EPA.Reader(path=folder, qc=True, log=False)

    df = reader._raw_reader(folder / 'hourly.csv')

    assert df['SO2'].iloc[0] == 1.0


# --------------------------------------------------------------------------- #
# Xact: the sample time comes from the rows being judged
# --------------------------------------------------------------------------- #
def test_xact_sample_time_is_taken_from_the_rows_at_qc(tmp_path):
    reader = Xact.Reader(path=tmp_path, qc=True, log=False)
    frame = reader._raw_reader(FIXTURES / 'Xact' / 'normal' / 'Xact_merged_test.csv')
    frame['SAMPLE_TIME'] = 15
    # What a read served entirely from the parse cache looks like: nothing was
    # parsed in this process, so nothing was remembered.
    reader._sample_time = None

    reader._QC(frame)

    assert reader._sample_time == 15
    assert reader.manual_mdl()['Fe'] == reader.manual_mdl(15)['Fe']


# --------------------------------------------------------------------------- #
# SMPS: one number for the counter limit, and the table is not a threshold
# --------------------------------------------------------------------------- #
def test_smps_cpc_max_conc_must_be_a_number():
    folder = FIXTURES / 'SMPS' / 'normal'
    with pytest.raises(TypeError, match='cpc_max_conc'):
        RawDataReader('SMPS', folder, log=False, cache='rebuild',
                      instrument_options={'cpc_max_conc': {'3022': 1e7}})


def test_smps_counter_table_is_not_a_qc_threshold(tmp_path):
    reader = SMPS.Reader(path=tmp_path, qc=True, log=False)
    with pytest.raises(ValueError, match='cpc_max_conc'):
        apply_qc_config(reader, {'thresholds': {'CPC_MAX_CONC': {'3772': 5e4}}})
