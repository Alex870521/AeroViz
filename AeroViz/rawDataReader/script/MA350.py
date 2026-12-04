from pandas import read_csv, concat
from pandas import DataFrame

from AeroViz.rawDataReader.core import AbstractReader, QCRule, WARNING
from AeroViz.rawDataReader.core.pre_process import _absCoe


class Reader(AbstractReader):
    """MA350 Aethalometer Data Reader

    A specialized reader for MA350 Aethalometer data files, which measure
    black carbon at multiple wavelengths and provide source apportionment.

    See ``docs/api/instruments/aethalometers/MA350.md`` for usage and
    ``docs/guide/reader-reference.md`` for the
    file layout, status codes and QC rules.
    """
    nam = 'MA350'

    # =========================================================================
    # Column Definitions
    # =========================================================================
    BC_COLUMNS = ['BC1', 'BC2', 'BC3', 'BC4', 'BC5']
    ABS_COLUMNS = ['abs_375', 'abs_470', 'abs_528', 'abs_625', 'abs_880']
    CAL_COLUMNS = ['abs_550', 'AAE', 'eBC']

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
    # Status Error Codes (bitwise flags)
    # =========================================================================
    ERROR_STATES = [
        1,       # Power Failure
        2,       # Start up
        4,       # Tape advance
        16,      # Optical saturation
        32,      # Sample timing error
        128,     # Flow unstable
        256,     # Pump drive limit
        2048,    # System busy
        8192,    # Tape jam
        16384,   # Tape at end
        32768,   # Tape not ready
        65536,   # Tape transport not ready
        262144,  # Invalid date/time
        524288,  # Tape error
    ]

    #: Named conditions in the status register, `{decimal: name}` — see
    #: `AbstractReader.STATUS_BITS`. `ERROR_STATES` decides what counts as an
    #: error; this map decides what it is called.
    STATUS_BITS = {
        1: 'Power Failure',
        2: 'Start up',
        4: 'Tape advance',
        16: 'Optical saturation',
        32: 'Sample timing error',
        128: 'Flow unstable',
        256: 'Pump drive limit',
        2048: 'System busy',
        8192: 'Tape jam',
        16384: 'Tape at end',
        32768: 'Tape not ready',
        65536: 'Tape transport not ready',
        262144: 'Invalid date/time',
        524288: 'Tape error',
    }

    def _raw_reader(self, file) -> DataFrame | None:
        """Read and parse raw MA350 Aethalometer data files.

        Returns all columns from the raw file. Column selection is deferred
        to _QC() and _process() stages.
        """
        _df = read_csv(file, parse_dates=['Date / time local'], index_col='Date / time local').rename_axis(
            "Time")

        _df = _df.rename(columns={
            'UV BCc': 'BC1',
            'Blue BCc': 'BC2',
            'Green BCc': 'BC3',
            'Red BCc': 'BC4',
            'IR BCc': 'BC5',
            'Biomass BCc  (ng/m^3)': 'BB mass',
            'Fossil fuel BCc  (ng/m^3)': 'FF mass',
            'Delta-C  (ng/m^3)': 'Delta-C',
            'AAE': 'AAE_ref',
            'BB (%)': 'BB',
        })

        return _df.loc[~_df.index.duplicated() & _df.index.notna()]

    def _QC(self, _df) -> DataFrame:
        """
        Perform quality control on MA350 Aethalometer raw data.

        QC Rules Applied (raw data only)
        ---------------------------------
        1. Status Error   : Invalid instrument status codes
        2. Invalid BC     : BC concentration outside 0-20000 ng/m³
        3. Insufficient   : Less than 50% hourly data completeness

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
        4. Validate AAE range and update QC_Flag
        """
        _index = _df.index.copy()

        # Calculate absorption coefficients, AAE, and eBC
        _df_cal = _absCoe(_df[self.BC_COLUMNS], instru=self.nam, specified_band=[550])

        # Preserve all original columns (metadata like BB mass, FF mass, Delta-C, etc.)
        non_bc_cols = [c for c in _df.columns if c not in self.BC_COLUMNS]
        df_out = concat([_df_cal, _df[non_bc_cols]], axis=1)

        # Validate AAE and update QC_Flag
        invalid_aae = (df_out['AAE'] < self.MIN_AAE) | (df_out['AAE'] > self.MAX_AAE)
        df_out = self.update_qc_flag(df_out, invalid_aae, 'Invalid AAE')

        # Log the combined summary: `Invalid AAE` can only be counted here,
        # once _absCoe has produced the AAE column.
        if self._qc_summary is not None:
            self.log_qc_summary(self.extend_qc_summary(
                self._qc_summary, df_out, 'Invalid AAE', invalid_aae,
                description=f'AAE outside valid range {self.MIN_AAE}-{self.MAX_AAE}'))

        return df_out.reindex(_index)
