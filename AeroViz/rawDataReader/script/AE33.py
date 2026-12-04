from pandas import Series, read_table, to_datetime, to_numeric, concat
from pandas import DataFrame

from AeroViz.rawDataReader.core import AbstractReader, QCRule, WARNING
from AeroViz.rawDataReader.core.pre_process import _absCoe


#: Codes `Status Error` tests bitwise: a row is an error when it shares a bit
#: with any non-whitelisted entry. Equivalent to "the field value is one of the
#: `'error'` states in `STATUS_FIELDS`" — `test_status_conditions` checks that
#: every state's severity agrees with what this list flags. `3` is redundant
#: (1 and 2 already cover it) but kept so `ignored_status_errors=[3]` stays a
#: valid whitelist entry. Bits 7–8 (tape) are absent on purpose: tape warnings
#: leave the data valid, and the tape *error* (384) is the advisory
#: `Tape Error` rule instead.
ERROR_STATES = [
    1,     # Operation: tape advance / fast calibration / warm-up
    2,     # Operation: first measurement – obtaining ATN0
    3,     # Operation: stopped
    4,     # Flow low/high by more than 0.5 LPM
    16,    # Calibrating LED
    32,    # LED calibration warning (at least one channel OK)
    64,    # Chamber error
    1024,  # Tests: stability test (and change tape procedure, 1024|2048)
    2048,  # Tests: clean air test (and leakage test, 2048|4096)
    4096,  # Tests: optical test
]

ERROR, WARN, INFO = 'error', 'warning', 'info'

#: The register is a set of multi-bit fields; see `AbstractReader.STATUS_FIELDS`.
#: Names follow the manual's table.
STATUS_FIELDS = {
    0b11: {                                     # bits 1–0: operation
        1: ('Tape advance / fast calibration / warm-up', ERROR),
        2: ('First measurement (obtaining ATN0)', ERROR),
        3: ('Stopped', ERROR),
    },
    0b1100: {                                   # bits 3–2: flow
        4: ('Flow low/high by more than 0.5 LPM', ERROR),
        8: ('Check flow status history', INFO),
        12: ('Flow low/high and check flow status history', ERROR),
    },
    0b110000: {                                 # bits 5–4: optical source (LEDs)
        16: ('Calibrating LED', ERROR),
        32: ('LED calibration warning (at least one channel OK)', ERROR),
        48: ('LED error (all channels calibration error, COM error)', ERROR),
    },
    0b1000000: {                                # bit 6: chamber
        64: ('Chamber error', ERROR),
    },
    0b110000000: {                              # bits 8–7: filter tape
        128: ('Tape warning (less than 30 spots left)', INFO),
        256: ('Tape last warning (stops when the black spool is reached)', INFO),
        384: ('Tape error (tape not moving, end of tape)', WARN),
    },
    0b1000000000: {                             # bit 9: setup file
        512: ('Setup warning', INFO),
    },
    0b1110000000000: {                          # bits 12–10: tests & procedures
        1024: ('Stability test', ERROR),
        2048: ('Clean air test', ERROR),
        3072: ('Change tape procedure', ERROR),
        4096: ('Optical test', ERROR),
        6144: ('Leakage test', ERROR),
    },
    1 << 13: {8192: ('External device connection error', INFO)},
    1 << 14: {16384: ('Automatic clean air test not acceptable (service recommended)', INFO)},
    1 << 15: {32768: ('CF card read/write problem', INFO)},
    1 << 16: {65536: ('Database reaching its limit (6×10⁶ lines)', INFO)},
}

#: Bits 8–7 and the value they take for "Tape error". Advisory by default
#: (`Tape Error` rule, severity warning): the spot the tape stopped on keeps
#: loading, so readings drift rather than vanish. Promote it per run with
#: `flag_severity={'Tape Error': 'error'}`; `ignored_status_errors=[384]`
#: switches it off.
TAPE_FIELD = 0b110000000
TAPE_ERROR = 384


def tape_error_rule(reader):
    """The advisory `Tape Error` QC rule shared by the AE33 and AE43."""
    def condition(df):
        if 'Status' not in df.columns or TAPE_ERROR in (reader.kwargs.get('ignored_status_errors') or []):
            return Series(False, index=df.index)
        codes = to_numeric(df['Status'], errors='coerce').fillna(0).astype('int64')
        return (codes & TAPE_FIELD) == TAPE_ERROR

    return QCRule(
        name='Tape Error',
        condition=condition,
        description='Filter tape not moving or at its end (status 384)',
        severity=WARNING,
    )


class Reader(AbstractReader):
    """AE33 Aethalometer Data Reader.

    A specialized reader for AE33 Aethalometer data files, which measure black carbon
    concentrations at seven wavelengths.

    See ``docs/api/instruments/aethalometers/AE33.md`` for usage and
    ``docs/guide/reader-reference.md`` for the
    file layout, status codes and QC rules.
    """
    nam = 'AE33'

    #: First line of a station-side backfill dump (pipe-delimited FETCH
    #: records). Not a daily log; `_raw_reader` skips these files.
    BACKFILL_MARKER = '# AE33 backfill'

    # =========================================================================
    # Column Definitions
    # =========================================================================
    BC_COLUMNS = ['BC1', 'BC2', 'BC3', 'BC4', 'BC5', 'BC6', 'BC7']
    ABS_COLUMNS = ['abs_370', 'abs_470', 'abs_520', 'abs_590', 'abs_660', 'abs_880', 'abs_950']
    CAL_COLUMNS = ['abs_550', 'AAE', 'eBC', 'Delta-C']
    BB_COLUMN = 'BB(%)'  # Biomass Burning percentage from source apportionment

    #: Delta-C = BC(370 nm) − BC(880 nm), in ng/m³. The UV-channel excess over
    #: the IR reference — a brown-carbon / biomass-burning tracer (Wang et al.
    #: 2011, Atmos. Environ.; Allen et al. 2004). Negative values (AAE < 1) are
    #: real and kept. Same name as the MA350's native `Delta-C` column.
    DELTA_C_BANDS = ('BC1', 'BC6')

    #: Per-wavelength loading-compensation parameter k of the dual-spot
    #: algorithm (Drinovec et al. 2015): BC = BC_spot / (1 − k·ATN). The
    #: instrument re-estimates k every timebase from the two spots and writes
    #: it to the raw file; typical |k| ≈ 1e-3, ≈0 for aged/coated aerosol,
    #: negative values occur. Passed through untouched as a loading-effect
    #: diagnostic — it is not used to re-compensate anything here.
    K_COLUMNS = ['K1', 'K2', 'K3', 'K4', 'K5', 'K6', 'K7']

    #: `Invalid AAE` needs the derived AAE column, so it is raised in
    #: `_process` via `update_qc_flag`, not as a `QCRule`.
    LATE_QC_FLAGS = ('Invalid AAE',)

    # =========================================================================
    # QC Thresholds
    # =========================================================================
    MIN_BC = 0           # Minimum BC concentration (ng/m³)
    MAX_BC = 20000       # Maximum BC concentration (ng/m³)
    MIN_AAE = 0.7        # Minimum valid AAE
    MAX_AAE = 3.0        # Maximum valid AAE — loose enough to keep BrC-rich
                         # biomass burning / dust episodes, where bulk AAE runs 2-3

    # =========================================================================
    # Status register — AE33 User's Manual Rev 1.70, Table 1 (pp. 50–51)
    # =========================================================================
    ERROR_STATES = ERROR_STATES
    STATUS_FIELDS = STATUS_FIELDS
    TAPE_FIELD = TAPE_FIELD
    TAPE_ERROR = TAPE_ERROR

    @classmethod
    def _inventory_sniff(cls, file) -> dict:
        with open(file, 'r', encoding='utf-8', errors='ignore') as fh:
            first = fh.readline()
        return {'kind': 'backfill dump' if first.startswith(cls.BACKFILL_MARKER) else 'daily log'}

    def _raw_reader(self, file) -> DataFrame | None:
        """Read and parse raw AE33 Aethalometer data files.

        Returns all columns from the raw file. Column selection is deferred
        to _QC() and _process() stages.
        """
        # Station-side backfill dumps (`AE33_<serial>_backfill_<ids>_<stamp>.dat`)
        # are not daily logs: a `#` comment preamble and pipe-delimited FETCH
        # records. They land in the same folder, match the same glob, and the
        # daily-log parser cannot read them. Skip quietly rather than report a
        # header mismatch every run.
        with open(file, 'r', encoding='utf-8', errors='ignore') as fh:
            first_line = fh.readline()
        if first_line.startswith(self.BACKFILL_MARKER):
            self.logger.debug(f'{file.name}: AE33 backfill dump (pipe-delimited), not a daily log; skipped')
            return None

        if file.stat().st_size / 1024 < 550:
            self.logger.warning(f'{file.name} may not be a whole daily data.')

        # AE33 stores date and time in separate columns 0 and 1; combine them
        # into a single datetime index. (pandas 3.0 removed the dict form of
        # `parse_dates` so the combine has to happen after the read.)
        _df = read_table(file, delimiter=r'\s+', skiprows=5, usecols=range(67))
        _df.columns = _df.columns.str.strip(';')

        date_col, time_col = _df.columns[0], _df.columns[1]
        _df.index = to_datetime(
            _df[date_col].astype(str) + ' ' + _df[time_col].astype(str),
            errors='coerce',
        )
        _df.index.name = 'time'
        _df = _df.drop(columns=[date_col, time_col])

        return _df.loc[~_df.index.duplicated() & _df.index.notna()]

    def _QC(self, _df) -> DataFrame:
        """
        Perform quality control on AE33 Aethalometer raw data.

        QC Rules Applied (raw data only)
        ---------------------------------
        1. Status Error    : Invalid instrument status codes
        2. Tape Error      : Tape not moving / end of tape (advisory)
        3. Invalid BC      : BC concentration outside 0-20000 ng/m³
        4. Insufficient    : Less than 50% hourly data completeness (advisory)

        Note: AAE validation is done in _process() after calculation.
        """
        _index = _df.index.copy()
        df_qc = _df.copy()

        # Warn if the status column is missing: `filter_error_status` would
        # otherwise report "no errors" for a renamed column.
        self.check_status_columns(df_qc, ['Status'])

        # Build QC rules declaratively
        qc = self.qc_builder()
        qc.add_rules([
            QCRule(
                name='Status Error',
                condition=lambda df: self.QC_control().filter_error_status(
                    df, self.ERROR_STATES,
                    ignored_values=self.kwargs.get('ignored_status_errors')),
                description='Invalid instrument status code detected'
            ),
            tape_error_rule(self),
            QCRule(
                name='Invalid BC',
                condition=lambda df: ((df[self.BC_COLUMNS] <= self.MIN_BC) |
                                      (df[self.BC_COLUMNS] > self.MAX_BC)).any(axis=1),
                description=f'BC concentration outside valid range {self.MIN_BC}-{self.MAX_BC} ng/m³'
            ),
            QCRule(
                name='Insufficient',
                condition=lambda df: self.QC_control().hourly_completeness_QC(
                    df[self.BC_COLUMNS], freq=self._resolved_freq or self.meta['freq']
                ),
                description='Less than 50% hourly data completeness',
                # Representativeness, not validity: the readings in a sparse
                # hour are fine, it is an average over that hour that would
                # misrepresent it. Users were losing the head and tail of
                # every read to this. Promote it per run with
                # flag_severity={'Insufficient': 'error'}.
                severity=WARNING,
            ),
        ])

        # Apply all QC rules and get flagged DataFrame
        df_qc = qc.apply(df_qc)

        # Store QC summary for combined output in _process()
        self._qc_summary = qc.get_summary(df_qc)

        return df_qc.reindex(_index)

    def _process(self, _df) -> DataFrame:
        """
        Calculate absorption coefficients and validate derived parameters.

        Processing Steps
        ----------------
        1. Calculate absorption coefficients at each wavelength
        2. Calculate AAE (Absorption Ångström Exponent)
        3. Calculate eBC (equivalent Black Carbon)
        4. Calculate Delta-C = BC1 − BC6 (370 nm − 880 nm)
        5. Validate AAE range and update QC_Flag

        Parameters
        ----------
        _df : pd.DataFrame
            Quality-controlled DataFrame with BC columns and QC_Flag

        Returns
        -------
        pd.DataFrame
            DataFrame with absorption coefficients, AAE, eBC, Delta-C, and updated QC_Flag
        """
        _index = _df.index.copy()

        # Calculate absorption coefficients, AAE, and eBC
        _df_cal = _absCoe(_df[self.BC_COLUMNS], instru=self.nam, specified_band=[550])

        # Delta-C: UV minus IR black carbon (ng/m³). NaN propagates from either band.
        uv, ir = self.DELTA_C_BANDS
        _df_cal['Delta-C'] = _df_cal[uv] - _df_cal[ir]

        # Combine with Status, K1–K7, BB(%), and the QC bookkeeping columns
        passthrough = [c for c in self.K_COLUMNS + [self.BB_COLUMN] if c in _df.columns]
        extra_cols = passthrough + ['Status'] + self.qc_columns(_df)
        df_out = concat([_df_cal, _df[extra_cols]], axis=1)

        # Validate AAE and update QC_Flag
        invalid_aae = (df_out['AAE'] < self.MIN_AAE) | (df_out['AAE'] > self.MAX_AAE)
        df_out = self.update_qc_flag(df_out, invalid_aae, 'Invalid AAE')

        # Log the combined summary: `Invalid AAE` can only be counted here,
        # once _absCoe has produced the AAE column.
        if self._qc_summary is not None:
            self.log_qc_summary(self.extend_qc_summary(
                self._qc_summary, df_out, 'Invalid AAE', invalid_aae,
                description=f'AAE outside valid range {self.MIN_AAE}-{self.MAX_AAE}'))

        # Reorder columns
        all_data_cols = self.BC_COLUMNS + self.ABS_COLUMNS + self.CAL_COLUMNS + passthrough
        return df_out[all_data_cols + self.qc_columns(df_out)].reindex(_index)
