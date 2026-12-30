import re

import numpy as np
from pandas import to_datetime, read_csv
from pandas import DataFrame, Series

from AeroViz.rawDataReader.core import AbstractReader, QCRule, WARNING


class Reader(AbstractReader):
    """TEOM Output Data Formats Reader

    A specialized reader for TEOM (Tapered Element Oscillating Microbalance)
    particulate matter data files with support for multiple file formats and
    comprehensive quality control.

    See ``docs/api/instruments/mass/TEOM.md`` for usage and
    ``docs/guide/reader-reference.md`` for the
    file layout, status codes and QC rules.
    """
    nam = 'TEOM'

    # =========================================================================
    # Column Definitions
    # =========================================================================
    PM_COLUMNS = ['PM_NV', 'PM_Total']
    # No OUTPUT_COLUMNS list: this reader deliberately returns every column,
    # instrument metadata included. One used to be declared here and never
    # applied, which read as a promise the reader did not keep.

    # =========================================================================
    # QC Thresholds
    # =========================================================================
    MAX_NOISE = 0.01    # Maximum acceptable noise level

    # Detection-limit handling (2026-12-24)
    # -------------------------------------------------------------------------
    # An FDMS TEOM reports PM_Total = base MC − reference MC, each from its own
    # 6-minute cycle. Near the detection limit — clean air, high humidity — a
    # single cycle is noise of a few µg/m³ either side of zero, and the
    # reference MC turns positive (PM_NV > PM_Total) just as often. That is not
    # a broken reading. Rejecting those 6-minute rows one by one (the old
    # `Non-positive` / `NV > Total` rules) kept only the upward half of the
    # noise: on TP's clean days 50–67 % of rows went, hourly means came out ~37 %
    # high against the co-located reference, and whole hours emptied. So the
    # sign tests now run on the HOURLY mean of the rows that passed the other
    # rules, and an hour is rejected only when that mean is beyond what the
    # noise can explain. Small negative values are kept as measured.
    MIN_HOURLY_MC = -2.0        # µg/m³; reject an hour whose mean PM_Total is below this
    HOURLY_NV_TOLERANCE = 2.0   # µg/m³; reject an hour whose mean PM_NV exceeds mean PM_Total by more
    # A step must also be this large (µg/m³) to count as a spike. Without a floor
    # the threshold is 3 × the median step, which on a clean day is a fraction of
    # a µg/m³, and ordinary cycle noise was being cut as spikes.
    SPIKE_MIN_CHANGE = 5.0
    # A disturbance (power glitch, pump start, something landing on the filter)
    # leaves the reported concentration on a shelf: three records up, about an
    # hour flat, three records down — the instrument's own averaging of one
    # bad step. `Spike` cuts the two ramps and used to leave the flat part,
    # status clean and noise low, as valid data (TP 2026-07-09: seven records
    # at 299 µg/m³). The shelves seen on three units in 2026 were 7–9 records.
    HELD_STEP_MAX_ROWS = 12     # longest run between two spike runs still read as one shelf
    HELD_STEP_CONTEXT = 3       # records each side that give the level outside the shelf

    # Per-run overrides: RawDataReader('TEOM', ..., instrument_options={'min_hourly_mc': -3.0}).
    # The constants can also be set per station through a QC config's `thresholds`.
    OPTIONS = AbstractReader.OPTIONS + ('min_hourly_mc', 'hourly_nv_tolerance')

    # Status condition register
    # -------------------------------------------------------------------------
    # The `status` column (raw `tmoStatusCondition_0` / `System status`) is a
    # 32-bit BITFIELD, not a flat code: the instrument OR-sums the active
    # warning bits and reports the decimal sum (TEOM 1405 / 1405-F manual,
    # Appendix A, Table A-1). So QC must test it bitwise — `ignored_status_errors`
    # can then whitelist an individual condition (e.g. a known dryer warning)
    # by its decimal value regardless of which other bits are co-set.
    #
    # Table A-1, as data rather than prose: a comment cannot tell anyone what
    # a status of 8 meant, and that is the only thing an operator actually
    # wants to know. `_status_condition_rows` decodes the register with this.
    # "A"/"B" = FDMS dual-channel sides.
    STATUS_BITS = {
        1 << 30: '%RH High Side A (>=98%)',
        1 << 29: 'Dryer A (>2)',
        1 << 28: 'Cooler A (>0.5C deviation)',
        1 << 27: 'Exchange Filter A (>90)',
        1 << 26: 'Flow A (>10% deviation)',
        1 << 25: 'Heaters Side A (>2% deviation)',
        1 << 24: 'Mass Transducer A (<10Hz)',
        1 << 22: '%RH High Side B (>=98%)',
        1 << 21: 'Dryer B (>2)',
        1 << 20: 'Cooler B (>0.5C deviation)',
        1 << 19: 'Exchange Filter B (>90)',
        1 << 18: 'Flow B (>10% deviation)',
        1 << 17: 'Heaters Side B (>2% deviation)',
        1 << 16: 'Mass Transducer B (<10Hz)',
        1 << 14: 'User I/O',
        1 << 13: 'FDMS Device',
        1 << 12: 'Head 1',
        1 << 11: 'Head 0',
        1 << 10: 'MFC 1',
        1 << 9: 'MFC 0',
        1 << 8: 'System Bus',
        1 << 7: 'Vacuum Pressure (<0.1 atm)',
        1 << 6: 'Case/Cap Heater (>2% deviation)',
        1 << 5: 'FDMS Valve',
        1 << 4: 'Bypass Flow (>10% deviation)',
        1 << 3: 'Ambient RH & Temp sensor',
        1 << 2: 'Database (log failure)',
        # Enclosure Temp is bit 1 (decimal 2). The table this was transcribed
        # from listed it as "bit 2" twice, alongside Database — decimal 2 is
        # bit 1, and encoding the typo would have made 2 and 4 the same
        # condition forever.
        1 << 1: 'Enclosure Temp (>60C)',
        1 << 0: 'Power Failure',
    }

    STATUS_COLUMN = 'status'
    STATUS_OK = 0  # 0 = no condition set ("Normal status")
    # Every set bit counts as an error by default (== the old `status != 0`
    # numeric behaviour), but bitwise mode lets a benign condition be cleared
    # per-bit via `ignored_status_errors`. Narrow this list once a site decides
    # which conditions are advisory vs data-invalidating.
    ERROR_STATES = [1 << b for b in range(32)]

    # =========================================================================
    # Format-specific column alias maps
    # =========================================================================
    # The 4M Series Open Path / 1405 / 1405-DF TEOMs share data but ship with
    # very different host software (operator-friendly remote-download GUI vs
    # raw USB SNMP-like export). Both alias maps are applied unconditionally
    # to every file — real-world exports frequently mix the two naming styles
    # within a single CSV (e.g. a remote-download file that carries a stray
    # `tmoTEOMAMC12Hr_0` column from a firmware that pre-populates SNMP names).
    # All keys map to the SAME short canonical names so downstream QC sees one
    # schema regardless of source.
    METADATA_ALIASES_REMOTE = {
        # Remote download / GUI export — Chinese month support, friendly names
        'Time Stamp': 'time',
        'System status': 'status',
        'PM-2.5 base MC': 'PM_NV',
        'PM-2.5 reference MC': 'PM_ref',
        'PM-2.5 MC': 'PM_Total',
        'PM-2.5 1-Hr MC': 'PM_1Hr',
        'PM-2.5 24-Hr MC': 'PM_24Hr',
        'PM-2.5 TEOM frequency': 'frequency',
        'PM-2.5 TEOM noise': 'noise',
        'PM-2.5 TEOM filter load': 'filter_load',
        'PM-2.5 TEOM filter pressure': 'filter_pressure',
        'PM-2.5 vol. flow rate': 'flow_rate',
        'Bypass volumetric flow rate': 'bypass_flow',
        'PM-2.5 air tube temp': 'air_tube_temp',
        'Cap temperature': 'cap_temp',
        'Case temperature': 'case_temp',
        'PM-2.5 cooler temp': 'cooler_temp',
        'PM-2.5 dryer dew point': 'dryer_dew_point',
        'Ambient temperature': 'ambient_temp',
        'Ambient relative humidity': 'ambient_RH',
        'Ambient pressure': 'ambient_pressure',
        'Vacuum pump pressure': 'pump_pressure',
    }
    METADATA_ALIASES_USB = {
        # USB / auto-export — SNMP-style `tmoXxx_0` names, ISO-ish timestamps
        'time_stamp': 'time',
        'tmoStatusCondition_0': 'status',
        'tmoTEOMABaseMC_0': 'PM_NV',
        'tmoTEOMARefMC_0': 'PM_ref',
        'tmoTEOMAMC_0': 'PM_Total',
        'tmoTEOMAMC1Hr_0': 'PM_1Hr',
        'tmoTEOMAMC12Hr_0': 'PM_12Hr',
        'tmoTEOMAFrequency_0': 'frequency',
        'tmoTEOMANoise_0': 'noise',
        'tmoTEOMAFilterLoad_0': 'filter_load',
        'tmoTEOMADryerDewPoint_0': 'dryer_dew_point',
        'tmoTEOMAFlowVolumetric_0': 'flow_rate',
        'tmoBypassFlowVolumetric_0': 'bypass_flow',
        'tmoTEOMAAirTubeHeatTemp_0': 'air_tube_temp',
        'tmoCapHeatTemp_0': 'cap_temp',
        'tmoCaseHeatTemp_0': 'case_temp',
        'tmoAmbientTemp_0': 'ambient_temp',
        'tmoAmbientRH_0': 'ambient_RH',
        'tmoVacPumpPressure_0': 'pump_pressure',
    }
    # Month NAMES that turn up where the timestamp format wants a number.
    # The GUI export localizes them ('八月'), and 1405 USB exports write the
    # English abbreviation ('10 - Aug - 2026 00:00:01') — both are normalized
    # to '08' before parsing. Strptime's own `%b` is deliberately NOT used:
    # it follows the process locale, so an English file would stop parsing
    # the moment the machine runs under a Chinese locale (and vice versa).
    # Keys are matched case-insensitively; `.lower()` leaves Chinese as-is.
    _MONTH_NAMES = {
        '一月': '01', '二月': '02', '三月': '03', '四月': '04',
        '五月': '05', '六月': '06', '七月': '07', '八月': '08',
        '九月': '09', '十月': '10', '十一月': '11', '十二月': '12',
        'january': '01', 'jan': '01', 'february': '02', 'feb': '02',
        'march': '03', 'mar': '03', 'april': '04', 'apr': '04',
        'may': '05', 'june': '06', 'jun': '06', 'july': '07', 'jul': '07',
        'august': '08', 'aug': '08', 'september': '09', 'sept': '09',
        'sep': '09', 'october': '10', 'oct': '10', 'november': '11',
        'nov': '11', 'december': '12', 'dec': '12',
    }
    # Longest-first alternation so '十一月' wins over '一月' and 'june' over
    # 'jun' — otherwise the shorter key eats the prefix and leaves a stray
    # character behind ('06e'), which parses as NaT just as silently.
    _MONTH_PATTERN = '|'.join(sorted(map(re.escape, _MONTH_NAMES), key=len, reverse=True))

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

    def _raw_reader(self, file) -> DataFrame | None:
        """Read and parse raw TEOM data files in various formats.

        Returns all columns from the raw file. Column selection is deferred
        to _QC() and _process() stages.

        Supported formats (auto-detected and logged):
        - 'remote': one timestamp column ('Time Stamp' / 'time_stamp') written
                    `dd - <month> - yyyy HH:MM:SS`, where <month> is a number,
                    a Chinese name or an English one
        - 'usb':    separate Date + Time columns, columns like 'tmoTEOMABaseMC_0'
        """
        _df = read_csv(file, skiprows=3, index_col=False)

        # Apply BOTH alias maps — real-world TEOM exports often mix conventions
        # (one file can carry both 'PM-2.5 base MC' and a leftover SNMP column).
        # Either key, if present, lands on the same short canonical name.
        _df = _df.rename(columns={**self.METADATA_ALIASES_REMOTE,
                                  **self.METADATA_ALIASES_USB})

        # Detect format from post-rename column presence and log it so a
        # mixed-source batch can be diagnosed without spelunking individual files.
        if 'time' in _df.columns:
            self.logger.debug(f"{file.name}: TEOM remote-download/auto-export format")
            _tm_idx = _df.time.astype(str).str.replace(
                self._MONTH_PATTERN,
                lambda m: self._MONTH_NAMES[m.group(0).lower()],
                regex=True, flags=re.IGNORECASE)
            _tm_idx = to_datetime(_tm_idx, errors='coerce', format='%d - %m - %Y %H:%M:%S')

            # A wholesale parse failure used to be invisible: every row became
            # NaT, the notna() filter below emptied the frame, and the batch
            # died on a generic "all files were empty" much further up. Say
            # which file and what the timestamp actually looked like.
            if len(_df) and _tm_idx.isna().all():
                self.logger.error(
                    f"{file.name}: no timestamp parsed — expected "
                    f"`dd - mm - yyyy HH:MM:SS`, got {_df.time.iloc[0]!r}. "
                    f"The file is being skipped as empty.")

            _df = _df.set_index(_tm_idx)

        elif 'Date' in _df.columns and 'Time' in _df.columns:
            self.logger.debug(f"{file.name}: TEOM USB-export format")
            _df['time'] = to_datetime(_df['Date'] + ' ' + _df['Time'], errors='coerce')
            _df.drop(columns=['Date', 'Time'], inplace=True)
            _df.set_index('time', inplace=True)

        else:
            # Loud, file-named error — easier to triage than the original
            # bare NotImplementedError because the operator can grep the log
            # for which file in a batch is the troublemaker.
            self.logger.error(
                f"{file.name}: unrecognized TEOM column layout — neither "
                f"`Time Stamp` (remote) nor `Date`+`Time` (USB) found after "
                f"rename. Cols seen: {list(_df.columns[:10])}...")
            raise NotImplementedError(
                f"Unsupported TEOM data format in {file.name}")

        _df.index.name = 'time'

        # Drop the 'time' column if it remains after set_index
        _df = _df.drop(columns=['time'], errors='ignore')

        # Remove duplicates and NaN indices
        return _df.loc[~_df.index.duplicated() & _df.index.notna()]

    def _row_rank(self, df) -> Series | None:
        """A row whose status is known to be good beats any other.

        Two units can log into one folder while one replaces the other; the
        faulty one must not displace the working one. Rows without a status
        rank with the bad ones, so they never replace a row that was judged.
        """
        if self.STATUS_COLUMN not in df.columns:
            return None
        return (self._status_error(df) | df[self.STATUS_COLUMN].isna()).astype(int)

    def _status_error(self, df) -> Series:
        """Rows with a non-whitelisted status bit set."""
        return self.QC_control().filter_error_status(
            df, error_codes=self.ERROR_STATES, status_column=self.STATUS_COLUMN,
            status_type='bitwise', ignored_values=self.ignored_status)

    def _QC(self, _df) -> DataFrame:
        """
        Perform quality control on TEOM particulate matter data.

        QC Rules Applied
        ----------------
        1. Status Error         : A status bit that is not whitelisted is set
        2. No Output            : PM_NV and PM_Total both exactly 0 (nothing computed yet)
        3. High Noise           : noise >= 0.01
        4. Spike                : Sudden value change, at least SPIKE_MIN_CHANGE µg/m³
        5. Held Step            : Records held between two spikes, off the level on both sides
        6. Below Hourly Limit   : the hour's mean PM_Total < MIN_HOURLY_MC (whole hour)
        7. Hourly NV > Total    : the hour's mean PM_NV > mean PM_Total + HOURLY_NV_TOLERANCE (whole hour)
        8. Insufficient         : Less than 50% hourly data completeness (advisory)

        Rules 6 and 7 average the rows that passed 1–5 over each clock hour; a
        single 6-minute value below zero, or with PM_NV above PM_Total, is
        detection-limit noise and is kept.
        """
        _index = _df.index.copy()
        df_qc = _df.copy()

        # Warn if the status column is missing: `filter_error_status` would
        # otherwise report "no errors" for a renamed column.
        self.check_status_columns(_df, [self.STATUS_COLUMN])

        # The row-level verdicts are computed once: the hourly rules average
        # only the rows these leave standing.
        status_bad = self._status_error(_df).reindex(df_qc.index, fill_value=False)
        # After a restart the instrument logs zeros in every mass field until its
        # first concentration is ready, with the status already clean. Two
        # independent channels both reading exactly 0.00000 is not a measurement.
        no_output = (df_qc['PM_NV'] == 0) & (df_qc['PM_Total'] == 0)
        noise_bad = df_qc['noise'] >= self.MAX_NOISE
        spike_bad = self.QC_control().spike_detection(
            df_qc[self.PM_COLUMNS], max_change_rate=3.0, min_abs_change=self.SPIKE_MIN_CHANGE
        )
        min_hourly = float(self.options.get('min_hourly_mc', self.MIN_HOURLY_MC))
        nv_tolerance = float(self.options.get('hourly_nv_tolerance', self.HOURLY_NV_TOLERANCE))
        held_bad = self._held_steps(df_qc, spike_bad)
        hourly = self._hourly_means(
            df_qc, keep=~(status_bad | no_output | noise_bad | spike_bad | held_bad))

        # Build QC rules declaratively
        qc = self.qc_builder()

        qc.add_rules([
            QCRule(
                name='Status Error',
                condition=lambda df: status_bad,
                description='Status condition register has a non-whitelisted warning bit set'
            ),
            QCRule(
                name='No Output',
                condition=lambda df: no_output,
                description='PM_NV and PM_Total are both exactly 0: no concentration computed yet'
            ),
            QCRule(
                name='High Noise',
                condition=lambda df: noise_bad,
                description=f'Noise level >= {self.MAX_NOISE}'
            ),
            QCRule(
                name='Spike',
                condition=lambda df: spike_bad,
                description=f'Sudden unreasonable value change (>= {self.SPIKE_MIN_CHANGE} µg/m³) detected'
            ),
            QCRule(
                name='Held Step',
                condition=lambda df: held_bad,
                description=f'Held between two spikes, >= {self.SPIKE_MIN_CHANGE} µg/m³ off the level on both sides'
            ),
            QCRule(
                name='Below Hourly Limit',
                condition=lambda df: hourly['PM_Total'] < min_hourly,
                description=f'Hourly mean PM_Total < {min_hourly} µg/m³ (whole hour)'
            ),
            QCRule(
                name='Hourly NV > Total',
                condition=lambda df: hourly['PM_NV'] > hourly['PM_Total'] + nv_tolerance,
                description=f'Hourly mean PM_NV > mean PM_Total + {nv_tolerance} µg/m³ (whole hour)'
            ),
            QCRule(
                name='Insufficient',
                condition=lambda df: self.QC_control().hourly_completeness_QC(
                    df[self.PM_COLUMNS], freq=self._resolved_freq or self.meta['freq']
                ),
                description='Less than 50% hourly data completeness',
                # Representativeness, not validity: the readings in a sparse
                # hour are fine, it is an average over that hour that would
                # misrepresent it. Users were losing the head and tail of
                # every read to this. Promote it per run with
                # qc=QC(severity={'Insufficient': 'error'}).
                severity=WARNING,
            ),
        ])

        # Apply all QC rules and get flagged DataFrame
        df_qc = qc.apply(df_qc)

        # Log QC summary
        self.log_qc_summary(qc.get_summary(df_qc))

        return df_qc.reindex(_index)

    def _held_steps(self, df: DataFrame, spike) -> Series:
        """Records on a shelf between two runs of spikes.

        A run of at most ``HELD_STEP_MAX_ROWS`` records that lies between two
        spike runs is a shelf when its median sits at least ``SPIKE_MIN_CHANGE``
        away, in the same direction, from the medians of the
        ``HELD_STEP_CONTEXT`` records before the first spike run and after the
        second. A real episode that rises and falls that sharply inside the
        window would look the same; none was found in a year of three units,
        and its two edges are already cut as spikes.
        """
        flagged = np.zeros(len(df), dtype=bool)
        mask = np.asarray(spike, dtype=bool)
        edges = np.flatnonzero(np.diff(np.r_[0, mask.astype(int), 0]))
        starts, ends = edges[::2], edges[1::2]          # each spike run is [start, end)
        for col in self.PM_COLUMNS:
            values = df[col].to_numpy(dtype=float)
            for k in range(len(starts) - 1):
                first, last = ends[k], starts[k + 1]    # the records between the two runs
                if not 0 < last - first <= self.HELD_STEP_MAX_ROWS:
                    continue
                levels = [values[max(0, starts[k] - self.HELD_STEP_CONTEXT):starts[k]],
                          values[first:last],
                          values[ends[k + 1]:ends[k + 1] + self.HELD_STEP_CONTEXT]]
                levels = [part[~np.isnan(part)] for part in levels]
                if not all(len(part) for part in levels):
                    continue
                before, held, after = (np.median(part) for part in levels)
                rise, fall = held - before, held - after
                if rise * fall > 0 and min(abs(rise), abs(fall)) >= self.SPIKE_MIN_CHANGE:
                    flagged[first:last] = True
        return Series(flagged, index=df.index)

    def _hourly_means(self, df: DataFrame, keep) -> DataFrame:
        """Each row's clock-hour mean of the PM columns over the ``keep`` rows.

        NaN where the hour has no kept row, so the hourly rules never fire on
        an hour that holds nothing to judge.
        """
        hour = df.index.floor('h')
        kept = df.loc[keep, self.PM_COLUMNS]
        means = kept.groupby(hour[keep.to_numpy()]).mean()
        return means.reindex(hour).set_axis(df.index)

    def _process(self, _df) -> DataFrame:
        """
        Calculate derived parameters from QC'd TEOM data.

        Calculates Volatile_Fraction = (PM_Total - PM_NV) / PM_Total, only where
        it is a fraction: PM_Total > 0 and 0 <= PM_NV <= PM_Total. Since small
        negative and NV > Total readings are kept (detection-limit noise), the
        ratio of such a row is meaningless and is left NaN.
        """
        _df = _df.copy()
        total, nv = _df['PM_Total'], _df['PM_NV']
        meaningful = (total > 0) & (nv >= 0) & (nv <= total)
        _df['Volatile_Fraction'] = ((total - nv) / total).where(meaningful).__round__(4)
        return _df
