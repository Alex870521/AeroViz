import json
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from AeroViz.rawDataReader.config.supported_instruments import meta
from AeroViz.rawDataReader.core.logger import ReaderLogger
from AeroViz.rawDataReader.core.qc import QCRule, QCFlagBuilder, ERROR, WARNING
from AeroViz.rawDataReader.core.time_grid import to_grid, split_by_schedule, to_grid_piecewise
from AeroViz.rawDataReader.core._ingest import CACHE_FORMAT, FileIngestMixin
from AeroViz.rawDataReader.core._output import OutputMixin
from AeroViz.rawDataReader.core._qc_bookkeeping import QCBookkeepingMixin
from AeroViz.rawDataReader.core.qc_code import native_code, output_qc
from AeroViz.rawDataReader.core.report import process_timeline_report
from AeroViz.rawDataReader.options import QC, Output, Cache, Log, UNSET, resolve_options

__all__ = ['AbstractReader', 'QCRule', 'QCFlagBuilder', 'ERROR', 'WARNING', 'CACHE_FORMAT']

#: Short aliases for the two QC bookkeeping columns (see `QCFlagBuilder`).
FLAG_COLUMN = QCFlagBuilder.FLAG_COLUMN
INVALID_COLUMN = QCFlagBuilder.INVALID_COLUMN

#: Accepted values of ``output_split``.
OUTPUT_SPLITS = ('none', 'month', 'year')


class AbstractReader(FileIngestMixin, QCBookkeepingMixin, OutputMixin, ABC):
    """
    Abstract class for reading raw data from different instruments.

    This class serves as a base class for reading raw data from various instruments. Each instrument
    should have a separate class that inherits from this class and implements the abstract methods.
    The abstract methods are `_raw_reader` and `_QC`.

    The class handles file management, including reading from and writing to pickle files, and
    implements quality control measures. It can process data in both batch and streaming modes.

    It is assembled from three parts, each in its own module, with the run
    itself (``__init__``, ``__call__``, the time grid) kept here:

    - ``_ingest.FileIngestMixin``: finding and parsing raw files, the parse
      cache, the pickle / CSV intermediates
    - ``_qc_bookkeeping.QCBookkeepingMixin``: the helpers readers call from
      ``_QC`` / ``_process`` and the per-rule summary
    - ``_output.OutputMixin``: resampling, ``df.attrs``, report and product CSVs

    ``_state.ReaderState`` lists the attributes and hooks those parts share.

    Attributes
    ----------
    nam : str
        Name identifier for the reader class
    path : Path
        Path to the raw data files
    meta : dict
        Metadata configuration for the instrument
    logger : ReaderLogger
        Custom logger instance for the reader
    reset : bool
        Flag to indicate whether to reset existing processed data
    append : bool
        Flag to indicate whether to append new data to existing processed data
    qc : bool or str
        Quality control settings
    qc_freq : str or None
        Frequency for quality control calculations
    """

    nam = 'AbstractReader'

    #: Opt in to keeping each resolution period on its own time grid when the
    #: files change sampling period over time (see `build_freq_schedule`).
    #: Off by default: a reader whose mixed detections are noise rather than a
    #: deliberate change is better served by the single most-common grid.
    PIECEWISE_FREQ = False

    #: Flags this reader raises in `_process` rather than through a `QCRule`,
    #: i.e. everything it passes to `update_qc_flag`. They never reach the
    #: `QCFlagBuilder`, so listing them here is what lets `flag_severity` name
    #: them without being rejected as unknown.
    LATE_QC_FLAGS: tuple[str, ...] = ()

    #: Summary table stashed by `_QC` for readers whose `_process` adds a
    #: further rule (see `extend_qc_summary`). None when `_QC` logged it itself.
    _qc_summary = None

    #: Machine-readable meaning of a bitwise status register:
    #: ``{decimal_bit_value: condition_name}``. Empty for readers whose status
    #: is not a bitfield, or whose manual table has not been transcribed yet —
    #: an incomplete map is worse than none, since a missing entry reads as
    #: "that condition never fired" rather than "we don't know what bit 9 is".
    STATUS_BITS: dict[int, str] = {}

    #: The same, for a register laid out as multi-bit *fields* rather than one
    #: condition per bit: ``{field_mask: {field_value: (name, severity)}}``.
    #: The AE33 manual's register is like this — bits 1–0 hold one of four
    #: operation states, 8–7 one of four tape states, 12–10 the running test —
    #: so ``3`` is "Stopped", not "tape advance and first measurement", and
    #: ``384`` is "Tape error", not two warnings at once. Decoding it bit by
    #: bit names combinations that are not what the instrument meant.
    #:
    #: ``severity`` says what QC does with the condition: ``'error'`` (it is
    #: what ``Status Error`` catches), ``'warning'`` (an advisory rule flags
    #: it, data kept) or ``'info'`` (decoded only, never flagged). A reader
    #: declares either this or ``STATUS_BITS``, not both.
    STATUS_FIELDS: dict[int, dict[int, tuple[str, str]]] = {}

    #: Column holding that register. Readers whose status lives elsewhere
    #: override it (TEOM uses lowercase `status`, APS `Status Flags`).
    STATUS_COLUMN = 'Status'

    #: How that column encodes the register. `'int'` is a decimal number (the
    #: aethalometers, TEOM); `'binary_string'` is a space-grouped bit string
    #: (APS: `'0000 0000 0000 0000'`). Declared rather than sniffed: `'0010'`
    #: is 10 read as a number and 2 read as bits, and guessing wrong renames
    #: every condition silently.
    STATUS_ENCODING = 'int'

    #: Decoded status conditions for the current run, filled in `__call__`
    #: while the raw frame (which still has the status column) is in hand.
    _status_conditions = None

    #: The summary as finally logged — captured by `log_qc_summary` so `_stamp`
    #: can put the per-rule verdict into df.attrs. Every reader ends its QC
    #: pipeline by logging, including the ones that extend the table in
    #: `_process`, so hooking the logger is what catches the *final* version.
    _qc_summary_final = None

    #: Per-rule counts over the last `RECENT_QC_HOURS` of recorded data, filled
    #: in `__call__` while the per-row flags still exist. ``qc_rules`` covers
    #: the whole read (often a year), so it names last spring's problem when a
    #: monitor asks why the latest hours are empty; this says what fired *now*.
    _qc_recent = None
    RECENT_QC_HOURS = 3

    # Names this reader accepts in `RawDataReader(instrument_options=...)`.
    # A subclass with settings of its own extends it.
    OPTIONS: tuple = ('raw_freq',)
    _qc_columns = None
    _outage_mask = None

    # The options of the read (rawDataReader/options.py). Class-level defaults
    # so a reader built without __init__ (tests do, via __new__) still has them.
    qc_options: QC | None = QC()
    output: Output = Output()
    cache: Cache = Cache()
    #: Appended to the output prefix to name the main CSV. The size-distribution
    #: readers set ``'_dNdlogDp'``: their main product is one of three weightings
    #: and is named like the other two.
    MAIN_SUFFIX = ''
    log: Log = Log()
    include: tuple = ()
    options: dict = {}

    def __init__(self,
                 path: Path | str,
                 reset: Any = UNSET,
                 qc: bool | str | QC = True,
                 *,
                 output: Output | Path | str | dict | bool | None = None,
                 cache: Cache | str | dict | bool | None = None,
                 include: tuple | list | str | None = None,
                 instrument_options: dict | None = None,
                 log: Log | str | dict | bool | None = None,
                 fill_missing: bool = True,
                 quiet: Any = UNSET,
                 log_level: Any = UNSET,
                 **flat) -> None:
        """
        Initialize the reader.

        Parameters
        ----------
        path : Path or str
            Folder holding the raw data files.
        qc : bool or QC, default True
            ``False`` skips QC; a :class:`QC` configures it.
        output, cache : Output, Cache, optional
            Which files are written, and what is reused from an earlier read.
        include : tuple of str, optional
            Extra columns for the returned frame (``'qc'``, ``'stats'``).
        instrument_options : dict, optional
            Settings of this instrument (``raw_freq``, ``size_range`` …), kept
            as ``self.options``.
        log : Log, optional
            What is printed and what the log file keeps.
        fill_missing
            As in :func:`RawDataReader`.
        reset, quiet, log_level, **flat
            The deprecated flat keywords (``reset``, ``save_pkl``,
            ``flag_severity`` …), resolved into the objects above.

        Notes
        -----
        Creates the output folder and the log. ``RawDataReader`` is the public
        entry point; it validates the call and warns about deprecated keywords
        before building a reader.
        """
        for name, value in (('reset', reset), ('quiet', quiet), ('log_level', log_level)):
            if value is not UNSET:
                flat[name] = value
        resolved = resolve_options(self.nam, qc=qc, output=output, cache=cache, include=include,
                                   instrument_options=instrument_options, log=log, flat=flat)
        self.qc_options = resolved.qc
        self.output = resolved.output
        self.cache = resolved.cache
        self.include = resolved.include
        self.log = resolved.log
        self.options = {**dict(resolved.unknown), **resolved.instrument_options}

        self.path = Path(path).expanduser()
        self.meta = meta[self.nam]

        # Output directory (customisable, default preserves original behaviour)
        _output_dir = self.output.dir
        if _output_dir is not None:
            output_folder = Path(_output_dir).expanduser()
        else:
            output_folder = self.path / f'{self.nam.lower()}_outputs'
        output_folder.mkdir(parents=True, exist_ok=True)
        self._output_folder = output_folder

        self.quiet = not self.log.console
        self.logger = ReaderLogger(self.nam, output_folder, self.log.level, quiet=self.quiet)

        # True / 'incremental' bypass the whole-frame pkl under {inst}_outputs/
        # and go through _read_raw_files; 'incremental' then reuses the per-file
        # parse cache (needs cache_dir) and only parses new or changed files.
        mode = self.cache.mode
        self.reset = mode in ('rebuild', 'incremental')
        self.append = mode == 'append'
        self._rebuild_parse_cache = mode == 'rebuild'
        self.qc_freq = self.qc_options.report_freq if self.qc_options is not None else None
        self.qc = False if self.qc_options is None else (self.qc_freq or True)  # if qc, then calculate rate
        self.raw_freq = self.options.get('raw_freq')
        self.fill_missing = fill_missing

        # Per-run reclassification of QC rules, e.g.
        # QC(severity={'Insufficient': 'warning'}) to keep sparse-hour readings.
        self.qc_severity_overrides = dict((self.qc_options.severity if self.qc_options else None) or {})

        # Metadata collected during a run, stamped onto df.attrs before return
        self._n_files: int | None = None          # number of raw files read this run
        self._resolved_freq: str | None = None    # native frequency resolved from the files
        self._freq_mixed = False      # True if files had differing resolutions
        #: [(period_start, freq), ...] when the files change resolution over
        #: time and the reader keeps each period on its own grid
        #: (`PIECEWISE_FREQ`); None for a single native grid.
        self._freq_schedule: list | None = None
        self._source_units: dict = {}       # file name -> unit it was exported in
        self._empty_files: list = []        # files that parsed to nothing (header only, backfill dump)
        self._timeline = None         # status changes for the end-of-read summary
        self.overall_rates: dict | None = None     # overall acquisition/yield/total rates dict

        # Rate/timeline report accumulated by `_generate_report`. Defaulted here
        # so a reader whose `_QC` produces no `QC_Flag` degrades to a
        # rate-less report instead of raising AttributeError in `__call__`.
        self.report_dict: dict = {}

        # Per-file parse cache (see core/parse_cache.py). Created per source
        # folder; the salt lets a reader fold parse-affecting options into the key.
        cache_dir = self.cache.dir
        self._parse_cache = None
        if cache_dir is not None:
            from AeroViz.rawDataReader.core.parse_cache import ParseCache
            self._parse_cache = ParseCache(cache_dir, self.nam, self.path, salt=self._parse_cache_salt())
        elif mode == 'incremental':
            self.logger.warning(
                "Cache(mode='incremental') without dir: nothing to reuse, every raw file is re-read.")

        # Threads used to parse raw files (I/O-bound on network / synced folders).
        # 1 = sequential, exactly the historical behaviour; results are merged in
        # file order either way, so the frame is identical.
        self._parse_workers = self.cache.workers

        # How the L3 CSV products are laid out on disk: one file, or one per
        # month / year (see _write_product). Validated in the factory too.
        self._output_split = self.output.split

        # Set by apply_qc_config (core/qc_config.py): extra outlier windows and the
        # record of what the config changed, for df.attrs['qc_config'].
        self._config_outliers: list = []
        self._qc_config_applied: dict | None = None

        # Selective output control
        self.save_pkl = self.cache.keep_pkl
        self.save_intermediate_csv = self.output.wants('intermediate')
        self.save_report = self.output.wants('report')
        # The main CSV — the frame the call returns. For the size-distribution
        # readers it IS the number distribution (`MAIN_SUFFIX`), so asking for
        # either name writes the one file.
        self.save_csv = self.output.wants('main') or (
            bool(self.MAIN_SUFFIX) and 'number' in (self.output.files or ()))

        # Output prefix (customisable)
        self._output_prefix = self.output.prefix or f'output_{self.nam.lower()}'

        # Cache file paths
        self.pkl_nam = output_folder / f'_read_{self.nam.lower()}_qc.pkl'
        self.csv_nam = output_folder / f'_read_{self.nam.lower()}_qc.csv'
        self.pkl_nam_raw = output_folder / f'_read_{self.nam.lower()}_raw.pkl'
        self.csv_nam_raw = output_folder / f'_read_{self.nam.lower()}_raw.csv'

        # Final output file paths (use custom prefix)
        self.csv_out = output_folder / f'{self._output_prefix}{self.MAIN_SUFFIX}.csv'
        self.report_out = output_folder / 'report.json'

    def __call__(self,
                 start: datetime = None,
                 end: datetime = None,
                 mean_freq: str = None,
                 ) -> pd.DataFrame:
        """
        Process data for a specified time range.

        Parameters
        ----------
        start : datetime, optional
            Start time for data processing; defaults to the data's first timestamp
        end : datetime, optional
            End time for data processing; defaults to the data's last timestamp
        mean_freq : str, optional
            Frequency for resampling the output; if None, no resampling is done
            and the data is returned at its native resolution

        Returns
        -------
        pd.DataFrame
            Processed and resampled data for the specified time range

        Notes
        -----
        The processed data is also saved to a CSV file.
        """

        _f_raw, _f_qc = self._run(start, end)

        if not self.qc:
            # The raw branch honours `mean_freq` too. It used to ignore it
            # silently, so `qc=False, mean_freq='1h'` returned native-resolution
            # data that looked hourly-averaged.
            _f_raw = self._resample(_f_raw, mean_freq)
            self._qc_columns = None
            return self._stamp(_f_raw, start, end, mean_freq=mean_freq, with_qc=False)

        # Keep the flag record for the report before it is dropped.
        qc_flag = _f_qc[FLAG_COLUMN].copy() if FLAG_COLUMN in _f_qc else None

        # Apply the verdict. `QC_Invalid` is what decides masking, NOT the mere
        # presence of a flag: an advisory flag (below a detection limit, an
        # upscale warning) is recorded without deleting the measurement. Frames
        # from a reader that predates severity — or a hand-built one — have no
        # verdict column, so fall back to "any flag invalidates".
        meta_columns = [c for c in (FLAG_COLUMN, INVALID_COLUMN) if c in _f_qc]
        if meta_columns:
            if INVALID_COLUMN in _f_qc:
                # `.eq(True)` rather than `.fillna(False).astype(bool)`: the
                # column arrives as object dtype (bools alongside NaN for rows
                # the builder never touched), and filling an object column is
                # exactly the silent-downcasting path pandas 2.2 deprecates and
                # pandas 3 changed. `.eq(True)` maps NaN to False by comparison
                # instead of by dtype coercion, so both versions agree.
                invalid_mask = _f_qc[INVALID_COLUMN].eq(True)
            else:
                invalid_mask = _f_qc[FLAG_COLUMN] != 'Valid'

            data_columns = [col for col in _f_qc.columns if col not in meta_columns]
            # Taken before the verdict blanks anything: afterwards a rejected
            # row and a row the instrument never recorded are both just NaN.
            has_values = _f_qc[data_columns].notna().any(axis=1)
            code = native_code(qc_flag, has_values, outage=self._outage_mask)
            kept = has_values & ~invalid_mask
            # Before the flag column is dropped: it is the only per-row record
            # of *which* rule fired.
            self._qc_recent = self._qc_recent_summary(_f_qc[meta_columns], has_values)

            if invalid_mask.any():
                _f_qc.loc[invalid_mask, data_columns] = np.nan

            # Neither column belongs in the public output.
            _f_qc.drop(columns=meta_columns, inplace=True)
            valid_mask = ~invalid_mask
        else:
            valid_mask = None
            code = kept = None

        # Generate data acquisition and quality rate report (instrument time
        # resolution). Yield counts rows that survived the verdict, so a row kept
        # under an advisory flag counts as data obtained.
        # Decode the status register before the raw frame goes out of scope —
        # the public output has no status column at all.
        self._status_conditions = self._status_condition_rows(_f_raw)

        self._generate_report(_f_raw.apply(pd.to_numeric, errors='coerce'),
                              _f_qc.apply(pd.to_numeric, errors='coerce'),
                              qc_flag=valid_mask if valid_mask is not None else qc_flag)

        # Resample only when a frequency is requested; otherwise return the
        # data at its native resolution (e.g. already-aggregated sources).
        _f_qc = self._resample(_f_qc, mean_freq)

        # Two numeric columns per output row saying why it holds what it holds
        # (core/qc_code.py). They ride in the CSV next to the data; the returned
        # frame carries them only when the caller asks (`include='qc'`, applied
        # in `RawDataReader`). A size distribution (`MAIN_SUFFIX`) is the
        # exception: its main CSV stays a pure diameter matrix, like the dS / dV
        # files, and the two columns go in the `_stats` file next to it.
        self._qc_columns = output_qc(code, kept, _f_qc.index, mean_freq)

        if self.save_csv:
            self._write_product(self.csv_out.stem,
                                _f_qc if self.MAIN_SUFFIX else self._with_qc_columns(_f_qc))

        # Generate timeline data (hourly values)
        # Drawn by the end-of-read summary (core.console_summary), not here.
        report_dict = process_timeline_report(self.report_dict, _f_qc, show_visual=False)
        self._timeline = report_dict.get('timeline')

        # Write report
        if self.save_report:
            with open(self.report_out, 'w') as f:
                json.dump(report_dict, f, indent=4)

        return self._stamp(_f_qc, start, end, mean_freq=mean_freq, with_qc=True)


    @abstractmethod
    def _raw_reader(self, file) -> pd.DataFrame | None:
        """
        Abstract method to read raw data files.

        Parameters
        ----------
        file : Path or str
            Path to the raw data file

        Returns
        -------
        pd.DataFrame
            Raw data read from the file

        Notes
        -----
        Must be implemented by child classes to handle specific file formats.
        """
        pass

    @abstractmethod
    def _QC(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Abstract method for quality control processing.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame containing raw data

        Returns
        -------
        pd.DataFrame
            Quality controlled data with QC_Flag column

        Notes
        -----
        Must be implemented by child classes to handle instrument-specific QC.
        This method should only check raw data quality (status, range, completeness).
        Derived parameter validation should be done in _process().
        """
        return df

    def _process(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Process data to calculate derived parameters.

        This method is called after _QC() to calculate instrument-specific
        derived parameters (e.g., absorption coefficients, AAE, SAE).

        Parameters
        ----------
        df : pd.DataFrame
            Quality-controlled DataFrame carrying ``QC_Flag`` and ``QC_Invalid``

        Returns
        -------
        pd.DataFrame
            DataFrame with derived parameters added and the QC columns updated

        Notes
        -----
        Default implementation returns the input unchanged.
        Override in child classes to implement instrument-specific processing.

        The method should:

        1. Calculate derived parameters for **every** row, flagged or not.
        2. Judge the derived parameters and record the verdict with
           ``update_qc_flag(df, mask, name, severity=...)``.
        3. Log the combined summary via ``extend_qc_summary`` + ``log_qc_summary``
           when it added a rule of its own.

        Do **not** skip rows that ``_QC`` already flagged. An earlier version of
        this docstring offered that as an optimisation; it is wrong twice over.
        L2's contract (rule R2, ``docs/guide/reader-reference.md`` §8) is to judge
        without destroying, so a derived value belongs in ``_read_*_qc.csv``
        whatever the verdict — that file is where a user goes to see *why* a row
        was rejected, and a NaN there answers nothing. And since severity
        arrived, a flagged row is not necessarily an invalid one: skipping
        "flagged" rows would silently drop derived values for rows that are kept.

        Rules are independent and deliberately overlap — one row can be both
        ``Status Error`` and ``Invalid AAE`` — so the per-rule counts in a QC
        summary do not sum to the total. ``Valid`` and ``Usable`` are the totals
        that mean something.
        """
        return df


    # ---- inventory() hook ----------------------------------------------------
    @classmethod
    def _inventory_sniff(cls, file: Path) -> dict:
        """Cheap per-file facts for ``inventory()`` from the first lines — format
        variant, layout, grid … Default: nothing. Must never read the whole file."""
        return {}


    def _timeIndex_process(self, _df, user_start=None, user_end=None, append_df=None) -> pd.DataFrame:
        """
        Process time index of the DataFrame.

        Parameters
        ----------
        _df : pd.DataFrame
            Input DataFrame to process
        user_start : datetime, optional
            User-specified start time
        user_end : datetime, optional
            User-specified end time
        append_df : pd.DataFrame, optional
            DataFrame to append to

        Returns
        -------
        pd.DataFrame
            DataFrame with processed time index

        Notes
        -----
        Frequency is resolved once per run in ``_read_raw_files`` (per-file
        detection, see ``self._resolved_freq``); this method only places the
        data on that grid via ``to_grid`` — snapping off-grid timestamps to
        their nearest bin without the duplicate-fill of ``method='nearest'``.
        """
        # Ensure index is DatetimeIndex
        if not isinstance(_df.index, pd.DatetimeIndex):
            _df.index = pd.to_datetime(_df.index, errors='coerce')
            # Filter out rows with invalid timestamps (NaT)
            _df = _df.loc[_df.index.notna()]

        freq = self._resolved_freq or self.meta['freq']

        # Append new data if provided
        if append_df is not None:
            _df = pd.concat([append_df.dropna(how='all'), _df.dropna(how='all')])
            _df = _df.loc[~_df.index.duplicated()]

        # Log how many timestamps were off the grid (now snapped, not dropped)
        n_off_grid = int((_df.index != _df.index.round(freq)).sum())
        if n_off_grid:
            self.logger.debug(f"Snapped {n_off_grid} off-grid timestamps to the {freq} grid.")

        if self._freq_schedule:
            return to_grid_piecewise(_df, self._freq_schedule, start=user_start, end=user_end,
                                     fill_missing=self.fill_missing, logger=self.logger)

        return to_grid(_df, freq, start=user_start, end=user_end,
                       fill_missing=self.fill_missing, logger=self.logger)

    def _schedule_attr(self) -> list | None:
        """The frequency schedule as plain lists (attrs / pickle / JSON safe)."""
        if not self._freq_schedule:
            return None
        return [[pd.Timestamp(start).isoformat(), freq] for start, freq in self._freq_schedule]

    def _hourly_completeness(self, df: pd.DataFrame, threshold: float = 0.5) -> pd.Series:
        """`hourly_completeness_QC` at the frequency each row was recorded at.

        With a single native grid this is the plain check. Under a frequency
        schedule each period is judged against its own expected points per
        hour; the check already scales an hour's expectation by how much of it
        the data spans, so the hour a period starts or ends in is handled.
        """
        qc = self.QC_control()
        if not self._freq_schedule:
            return qc.hourly_completeness_QC(
                df, freq=self._resolved_freq or self.meta['freq'], threshold=threshold)
        mask = pd.Series(False, index=df.index)
        for freq, rows in split_by_schedule(df.index, self._freq_schedule):
            part = qc.hourly_completeness_QC(df[rows], freq=freq, threshold=threshold)
            mask.loc[part.index] = part
        return mask


    def _run(self, user_start, user_end) -> tuple:
        """
        Main execution method for data processing.

        Parameters
        ----------
        user_start : datetime
            Start time for processing
        user_end : datetime
            End time for processing

        Returns
        -------
        tuple[pd.DataFrame, pd.DataFrame]
            Raw and quality-controlled frames for the requested range.

        Notes
        -----
        Two layers. ``_load_or_parse`` returns the *canonical* parsed frames
        (from the pkl cache when valid, else by reading the raw files). The
        presentation step below — grid placement to the requested range, with
        ``fill_missing`` — runs on **every** call, so a cache hit honours the
        current call's range/``fill_missing`` instead of replaying whatever was
        stored. Parse provenance restored by ``_load_or_parse`` feeds the
        ``df.attrs`` stamp in ``__call__``.
        """
        raw_base, qc_base = self._load_or_parse()

        # Presentation layer (applied every call, cache hit or fresh)
        _f_raw = self._timeIndex_process(raw_base, user_start, user_end)
        _f_qc = self._timeIndex_process(qc_base, user_start, user_end)
        _f_qc = self._outlier_process(_f_qc)

        return _f_raw, _f_qc

