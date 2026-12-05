import time
from datetime import datetime
from pathlib import Path
from typing import Literal

from pandas import DataFrame, Grouper, Timedelta

from AeroViz.rawDataReader.config.supported_instruments import meta, pending, removed
from AeroViz.rawDataReader.core.console_summary import print_header, print_summary
from AeroViz.rawDataReader.script import *

from AeroViz.rawDataReader.inventory import inventory
from AeroViz.rawDataReader.qc_report import write_qc_report
from AeroViz.rawDataReader.netcdf import to_netcdf, read_netcdf
from AeroViz.rawDataReader.core.qc_code import decode_qc, QC_CODES

__all__ = ['RawDataReader', 'inventory', 'write_qc_report', 'to_netcdf', 'read_netcdf',
           'decode_qc', 'QC_CODES']


def RawDataReader(instrument: str,
                  path: Path | str,
                  reset: bool | str = False,
                  qc: bool | str = True,
                  start: datetime | str | None = None,
                  end: datetime | str | None = None,
                  mean_freq: str | None = None,
                  size_range: tuple[float, float] | None = None,
                  append_stats: bool = False,
                  append_diagnostics: bool = False,
                  keep_qc_flag: bool = False,
                  size_dist_outputs: tuple[str, ...] | list[str] | None = None,
                  fill_missing: bool = True,
                  ignored_status_errors: list[str] | None = None,
                  flag_severity: dict[str, str] | None = None,
                  qc_config: dict | Path | str | None = None,
                  output_dir: Path | str | None = None,
                  output_prefix: str | None = None,
                  save_pkl: bool = True,
                  save_intermediate_csv: bool = True,
                  save_report: bool = True,
                  save_csv: bool = True,
                  cache_dir: Path | str | None = None,
                  parse_workers: int = 1,
                  output_split: Literal['none', 'month', 'year'] = 'none',
                  quiet: bool = False,
                  log_level: Literal['DEBUG', 'INFO', 'WARNING', 'ERROR'] = 'INFO',
                  **kwargs) -> DataFrame:
    """
    Factory function to instantiate the appropriate reader module for a given instrument and
    return the processed data over the specified time range.

    Parameters
    ----------
    instrument : str
        The instrument name for which to read data, must be a valid key in the meta dictionary

    path : Path or str
        The directory where raw data files for the instrument are stored

    reset : bool or str
        Data processing control mode:
        False (default) - Use existing processed data if available
        True - Force reprocess all data from raw files (and rebuild the
            per-file parse cache when ``cache_dir`` is given)
        'incremental' - Re-read the folder, but parse only files that are new
            or changed since the last run and reuse the rest from ``cache_dir``.
            QC / gridding / resampling still run on the whole series, so the
            result equals a ``reset=True`` read. Without ``cache_dir`` this is
            the same as ``True``.
        'append' - Add new data to existing processed data (whole-frame pkl)

    qc : bool or str
        Quality control and rate calculation mode:
        True (default) - Apply QC and calculate overall rates
        False - Skip QC and return raw data only
        str - Calculate rates at specified intervals:
            'W' - Weekly rates
            'MS' - Month start rates
            'QS' - Quarter start rates
            'YS' - Year start rates
            Can add number prefix (e.g., '2MS' for bi-monthly)

    start : datetime or str, optional
        Start time for filtering the data. If omitted, starts at the first
        timestamp the files contain.

    end : datetime or str, optional
        End time for filtering the data. If omitted, ends at the last timestamp
        the files contain. Omit both ``start`` and ``end`` to get full coverage;
        check ``df.attrs['coverage_start'/'coverage_end']`` for what was found.

    mean_freq : str, optional
        Resampling frequency for averaging the output (e.g. '1h', '30min', '1D').
        If omitted, the data is returned at its native resolution — no
        resampling. Useful for already-aggregated / second-hand sources
        (e.g. EPA, IGAC, BAM1020).

    size_range : tuple[float, float], optional
        Size range in nanometers (min_size, max_size) for SMPS/APS data filtering

    append_stats : bool, default=False
        SMPS/APS only. The reader returns the dN/dlogDp distribution (diameters
        as columns). When True, the derived summary statistics (total / GMD /
        GSD / mode, per weighting and mode) are appended as extra columns of the
        returned frame. The default (False) keeps the return value a clean PSD
        matrix so it can be passed straight to ``psd_stats`` / ``merge_psd`` /
        ``SizeDist``; the statistics are always also written to
        ``{prefix}_stats.csv`` alongside the ``_dNdlogDp`` / ``_dSdlogDp`` /
        ``_dVdlogDp`` distribution files.

    keep_qc_flag : bool, default=False
        Append two numeric columns to the returned frame saying why each row
        holds what it holds. ``QC_Code`` is a bit mask on one table shared by
        every instrument (``df.attrs['qc_codes']``; ``decode_qc`` spells it
        out): ``0`` Valid, ``1`` No Data (nothing was recorded — QC removed
        nothing), ``2`` Status Error, ``4`` Invalid Value, ... so ``6`` is a
        row with both of the last two. ``QC_Valid`` is the share of the row's
        native readings that hold a kept value (0–1). With ``mean_freq`` the
        code is the OR over the period and ``QC_Valid`` says how much of it
        survived. The output CSV always has both columns; the default (False)
        keeps the returned frame to the measurements. Ignored with
        ``qc=False``.

    append_diagnostics : bool, default=False
        APS only. Append the per-scan instrument diagnostics (Event 1–4, dead
        time, laser power / current, APD voltage / temperature, inlet pressure,
        total / sheath flow, pump voltages, box temperature) to the returned
        frame, averaged onto ``mean_freq`` like the bins. QC never masks them:
        a rejected scan keeps its diagnostics. They are always also written to
        ``{prefix}_diagnostics.csv`` (unless left out of ``size_dist_outputs``).
        Keep the default for anything fed to ``psd_stats`` / ``merge_psd``.

    size_dist_outputs : tuple of str, optional
        SMPS/APS only. Which sidecar files to write next to the main output,
        from ``('number', 'surface', 'volume', 'stats', 'diagnostics')``;
        default all (``'diagnostics'`` is APS only).
        Surface and volume are derived from number (``π·d²·dN``, ``π/6·d³·dN``)
        and are 70–80 MB each for a year of 6-minute scans, so a pipeline that
        stores only ``dN/dlogDp`` passes ``('number', 'stats')``. The returned
        frame is unaffected; ``append_stats`` still works with ``'stats'`` left
        out (the statistics are computed but not written).

    fill_missing : bool, default=True
        Time-grid coverage of the output:
        True - reindex/pad out to the full requested [start, end] range
            (historical behaviour; a short file can become a large mostly-NaN
            frame).
        False - clamp the grid to the data's actual coverage, so the output
            never extends past what the files contain. Use ``df.attrs`` for the
            requested-vs-actual range.

    ignored_status_errors : list, optional
        Whitelist of statuses that should NOT be treated as a Status Error
        during QC, for operator-known benign warnings — without rewriting the
        raw files. Supported on every instrument with a status check; the
        whitelist is interpreted in that instrument's status mode (entries
        that don't fit are skipped, so the same call is safe across readers):
          - SMPS (text): comma-separated string tokens; a row is accepted when
            every token is the OK value or whitelisted, e.g.
            ``ignored_status_errors=['Low aerosol flow', 'Neutralizer not active']``.
          - Aurora / NEPH (numeric): numeric status codes treated as OK,
            e.g. ``[4, 16]``.
          - AE33 / AE43 / BC1054 / MA350 / TEOM (bitwise): integer error
            codes/bits to drop from the error definition, e.g. ``[536870912]``
            to ignore the TEOM "Dryer A" status bit.
          - APS (binary_string): integer bit masks cleared before testing,
            e.g. ``[1, 2]``.

    flag_severity : dict, optional
        Reclassify QC rules for this run: ``{flag_name: 'error' | 'warning'}``.
        Only ``'error'`` flags mask the row in the output; ``'warning'`` flags are
        recorded in ``QC_Flag`` and the log but keep their measurements. Use it
        when a flag describes a circumstance rather than a broken reading, e.g.::

            # tighten an advisory flag back into an invalidating one
            RawDataReader('SMPS', path, flag_severity={'Insufficient': 'error'})

        Rules ship as ``'error'`` except ``Insufficient`` (every size/optical
        reader), OCEC's ``Below MDL`` and Xact's ``Upscale Warning``, which
        describe a circumstance rather than a broken reading and are advisory.

        Demoting a rule to ``'warning'`` is the closest thing to switching one
        QC check off: the rule still runs and still records in ``QC_Flag``, but
        the row keeps its values. There is no way to stop a rule running short
        of ``qc=False``, which skips QC entirely.

        Flags raised after the main QC pass can be named too — currently
        ``'Invalid AAE'`` on the four aethalometers. A key naming no rule of the
        instrument being read raises ``ValueError`` rather than being ignored,
        so a typo (or a rule borrowed from another instrument) cannot look
        applied while QC carries on unchanged.

    qc_config : dict or Path or str, optional
        QC settings from one document (dict, or a ``.yaml`` / ``.json`` path):
        reader thresholds (upper-case class constants such as ``MAX_BC``),
        ``ignored_status_errors``, ``flag_severity`` and ``outliers`` windows,
        under ``defaults``, the instrument name, and ``stations: {NZ: …}`` for
        per-station overrides (station = first two letters of the folder name).
        Explicit keyword arguments win over the file. What was applied is
        recorded in ``df.attrs['qc_config']``. Schema and precedence:
        ``AeroViz.rawDataReader.core.qc_config``.

    output_dir : Path or str, optional
        Directory for all output files (pkl, csv, log, report).
        Default: ``path/{instrument}_outputs/``

    output_prefix : str, optional
        Prefix for output file names (e.g., ``'NZ_smps'`` → ``NZ_smps.csv``).
        Default: ``output_{instrument}``

    save_pkl : bool, default=True
        Whether to save pickle cache files. Existing pickles are still read
        when ``reset=False`` regardless of this setting.

    save_intermediate_csv : bool, default=True
        Whether to save intermediate ``_read_*_qc.csv`` / ``_read_*_raw.csv`` files.

    save_report : bool, default=True
        Whether to save ``report.json``.

    cache_dir : Path or str, optional
        Root of the per-file parse cache (one sub-folder per instrument and
        source folder). Keyed by file name, size, mtime, reader and AeroViz
        version, so a changed or re-uploaded file is parsed again and a deleted
        one is pruned. Point it at a local scratch path you own — entries are
        pickles — never at a shared or synced location. With ``cache_dir`` set,
        ``reset='incremental'`` is the hourly-pipeline mode and ``reset=True``
        the full rebuild.

    parse_workers : int, default=1
        Threads used to parse the raw files. 1 keeps the historical sequential
        read. Parsing is mostly I/O, so 4 is a good value for folders on a
        network share or a synced drive (a year of hourly TEOM logs is a few
        thousand small files). Files are merged in name order whichever thread
        finished first, so the result is the same at any setting.

    output_split : {'none', 'month', 'year'}, default='none'
        Layout of the CSV products (``{prefix}.csv`` and the SMPS/APS sidecars;
        ``report.json`` stays one file). ``'none'`` writes one file per
        product; ``'month'`` / ``'year'`` write ``{stem}_YYYY-MM.csv`` /
        ``{stem}_YYYY.csv`` per period present in the output. Files whose
        content did not change are not rewritten (their mtime is untouched),
        so on a synced drive a growing dataset uploads only the current
        period. Switching layout removes the other layout's files.

    save_csv : bool, default=True
        Whether to save ``{prefix}.csv`` — the frame the call returns. Switch
        off when only the returned DataFrame is used, or when the SMPS/APS
        ``_dNdlogDp`` / ``_stats`` sidecars already hold what you need (the
        main CSV duplicates ``_dNdlogDp`` and is tens of MB for a year of
        6-minute scans).

    quiet : bool, default=False
        Suppress all console output (progress bar, timeline, log messages).
        Log file is still written.

    log_level : {'DEBUG', 'INFO', 'WARNING', 'ERROR'}
        Logging level for the log file (default: 'INFO')

    **kwargs
        Additional arguments to pass to the reader module

    Returns
    -------
    pd.DataFrame
        Processed data with specified QC and time range.

        Reader metadata is attached to ``df.attrs`` (survives pickling and
        ``resample`` in pandas >= 2):

        - Always: ``instrument``, ``station``, ``source_path``, ``n_files``,
          ``coverage_start`` / ``coverage_end`` (the real file span, ignoring
          NaN padding), ``requested_start`` / ``requested_end``, ``raw_freq``,
          ``aeroviz_version``, ``processed_at``.
        - When ``qc`` is enabled, additionally: ``mean_freq``, ``qc_applied``,
          ``qc_freq``, ``acquisition_rate``, ``yield_rate``, ``total_rate``.

        ``coverage_*`` is ``None`` when no data falls in the requested range.

    Raises
    ------
    ValueError
        If QC mode or mean_freq format is invalid
    TypeError
        If parameters are of incorrect type
    KeyError
        If instrument name is not found in the supported instruments list, or if
        it names an instrument withdrawn from the reader (pre-aggregated,
        second-hand data — the message carries the migration advice)
    NotImplementedError
        If it names a real instrument whose reader has not been written yet
    FileNotFoundError
        If path does not exist or cannot be accessed

    See Also
    --------
    AeroViz.rawDataReader.core.AbstractReader
        A abstract reader class for reading raw data from different instruments

    Examples
    --------
    >>> from AeroViz import RawDataReader
    >>>
    >>> # Using string inputs
    >>> df_ae33 = RawDataReader(
    ...     instrument='AE33',
    ...     path='/path/to/your/data/folder',
    ...     reset=True,
    ...     qc='1MS',
    ...     start='2024-01-01',
    ...     end='2024-06-30',
    ...     mean_freq='1h',
    ... )

    >>> # Using Path and datetime objects
    >>> from pathlib import Path
    >>> from datetime import datetime
    >>>
    >>> df_ae33 = RawDataReader(
    ...     instrument='AE33',
    ...     path=Path('/path/to/your/data/folder'),
    ...     reset=True,
    ...     qc='1MS',
    ...     start=datetime(2024, 1, 1),
    ...     end=datetime(2024, 6, 30),
    ...     mean_freq='1h',
    ... )
    """

    # Dynamically build instrument class map from meta configuration
    # This avoids hardcoding the list and automatically includes new instruments
    import AeroViz.rawDataReader.script as script_module
    instrument_class_map = {}
    for instrument_name in meta.keys():
        if hasattr(script_module, instrument_name):
            instrument_class_map[instrument_name] = getattr(script_module, instrument_name)

    # Instruments deliberately withdrawn from the reader (pre-aggregated,
    # second-hand data) get the migration advice instead of a bare "not valid".
    if instrument in removed:
        raise KeyError(
            f"'{instrument}' is no longer read by RawDataReader. {removed[instrument]}")

    # Real instruments still waiting for a reader: say so plainly rather than
    # failing with an abstract-class TypeError deeper in.
    if instrument in pending and instrument not in instrument_class_map:
        raise NotImplementedError(pending[instrument])

    # Check if the instrument name is in the map
    if instrument not in instrument_class_map:
        raise KeyError(f"Instrument name '{instrument}' is not valid. \nMust be one of: {list(instrument_class_map.keys())}")

    # Check if path exists and is a directory
    if not isinstance(path, Path):
        path = Path(path)
    if not path.exists() or not path.is_dir():
        raise FileNotFoundError(f"The specified path '{path}' does not exist or is not a directory.")

    # Validate the QC frequency
    if isinstance(qc, str):
        try:
            Grouper(freq=qc)
        except (ValueError, TypeError):
            raise ValueError(f"Invalid frequency: {qc}. Must be one of: "
                             f"W (week), MS (month start), QS (quarter start), YS (year start)")

    # Convert and verify input times. Both are optional: omit both to get the
    # files' full coverage, or pass just one side to bound only that end.
    # (string -> datetime conversion is naturally skipped when the value is None)
    if isinstance(start, str):
        try:
            start = datetime.fromisoformat(start.replace('Z', '+00:00'))
        except ValueError as e:
            raise ValueError(
                f"Invalid start time format. Please use ISO format (YYYY-MM-DD or YYYY-MM-DD HH:MM:SS): {e}")

    if isinstance(end, str):
        try:
            end = datetime.fromisoformat(end.replace('Z', '+00:00'))
        except ValueError as e:
            raise ValueError(
                f"Invalid end time format. Please use ISO format (YYYY-MM-DD or YYYY-MM-DD HH:MM:SS): {e}")

    if start is not None and end is not None and end <= start:
        raise ValueError(f"Invalid time range: start {start} is after end {end}")

    # Treat a bare end date (midnight) as end-of-day so the final day is included.
    if end is not None and end.hour == 0 and end.minute == 0:
        end = end.replace(hour=23, minute=59, second=59)

    # Verify the mean_freq format (only when resampling is requested)
    if mean_freq is not None:
        try:
            Timedelta(mean_freq)
        except ValueError:
            raise ValueError(
                f"Invalid mean_freq: '{mean_freq}'. It should be a valid frequency string (e.g., '1h', '30min', '1D').")

    # Validate size range
    if size_range is not None:
        SIZE_RANGE_INSTRUMENTS = ['SMPS', 'APS', 'GRIMM']
        if instrument not in SIZE_RANGE_INSTRUMENTS:
            raise ValueError(f"Size range filtering is only supported for {SIZE_RANGE_INSTRUMENTS}")

        min_size, max_size = size_range
        if not isinstance(min_size, (int, float)) or not isinstance(max_size, (int, float)):
            raise ValueError("Size range values must be numeric")
        if min_size >= max_size:
            raise ValueError("Minimum size must be less than maximum size")

        if instrument == 'SMPS':
            if not (1 <= min_size <= 1000) or not (1 <= max_size <= 1000):
                raise ValueError("SMPS size range must be between 1 and 1000 nm")
        elif instrument == 'APS':
            if not (500 <= min_size <= 20000) or not (500 <= max_size <= 20000):
                raise ValueError("APS size range must be between 500 and 20000 nm")

        kwargs.update({'size_range': size_range})

    if output_split not in ('none', 'month', 'year'):
        raise ValueError(f"output_split must be 'none', 'month' or 'year'; got {output_split!r}")
    if size_dist_outputs is not None:
        from AeroViz.rawDataReader.script._size_dist_output import wanted_outputs
        wanted_outputs({'size_dist_outputs': size_dist_outputs})   # raises on unknown names

    # qc_config: whitelist / severities must be in kwargs before construction
    # (the reader reads them in __init__); thresholds / outliers go on the
    # instance afterwards. Explicit arguments always win over the document.
    from AeroViz.rawDataReader.core.qc_config import load_qc_config, resolve_qc_config, apply_qc_config
    qc_resolved = resolve_qc_config(load_qc_config(qc_config), instrument, Path(path).name[:2])
    if ignored_status_errors is None and qc_resolved.get('ignored_status_errors'):
        ignored_status_errors = list(qc_resolved['ignored_status_errors'])
    if qc_resolved.get('flag_severity'):
        flag_severity = {**qc_resolved['flag_severity'], **(flag_severity or {})}
    if flag_severity is not None:
        invalid = {k: v for k, v in flag_severity.items() if v not in ('error', 'warning')}
        if invalid:
            raise ValueError(
                f"flag_severity values must be 'error' or 'warning'; got {invalid}")

    kwargs.update({
        'append_stats': append_stats,
        'append_diagnostics': append_diagnostics,
        'size_dist_outputs': size_dist_outputs,
        'fill_missing': fill_missing,
        'ignored_status_errors': ignored_status_errors,
        'flag_severity': flag_severity,
        'output_dir': output_dir,
        'output_prefix': output_prefix,
        'save_pkl': save_pkl,
        'save_intermediate_csv': save_intermediate_csv,
        'save_report': save_report,
        'save_csv': save_csv,
        'cache_dir': cache_dir,
        'parse_workers': parse_workers,
        'output_split': output_split,
        'quiet': quiet,
        'log_level': log_level,
    })

    # Instantiate the class and return the instance
    started = time.time()
    reader_module = instrument_class_map[instrument].Reader(
        path=path,
        reset=reset,
        qc=qc,
        **kwargs
    )
    if qc_resolved:
        apply_qc_config(reader_module, qc_resolved, source=qc_config)
    # Console: a header now, then only the progress bar; everything the read
    # logs is held back and rendered as one grouped summary afterwards — here,
    # after the reader returns, because SMPS/APS/Xact write their sidecars
    # (dN/dS/dV, stats, element reliability) after the core output. The log
    # file gets every message as it happens either way.
    if not quiet:
        print_header(instrument, path, start, end)
    try:
        result = reader_module(
            start=start,
            end=end,
            mean_freq=mean_freq,
        )
    except Exception:
        if not quiet:      # what was collected before the failure still matters
            print_summary(reader_module, started=started, mean_freq=mean_freq, failed=True)
        raise
    if not quiet:
        print_summary(reader_module, started=started, mean_freq=mean_freq)
    if keep_qc_flag:
        result = _with_qc_flag(result, reader_module._qc_columns)
    return result


def _with_qc_flag(result: DataFrame, qc_columns) -> DataFrame:
    """Append ``QC_Code`` / ``QC_Valid`` as the last columns, keeping attrs.

    Done here, after the reader has returned, because the size-distribution
    readers post-process the frame as a diameter matrix first.
    """
    if qc_columns is None:
        return result
    out = result.copy()
    aligned = qc_columns.reindex(out.index)
    out['QC_Code'] = aligned['QC_Code'].fillna(1).astype('int64')
    out['QC_Valid'] = aligned['QC_Valid'].fillna(0.0)
    out.attrs = dict(result.attrs)
    return out
