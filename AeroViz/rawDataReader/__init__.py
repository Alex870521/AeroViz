import time
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any

from pandas import DataFrame, Grouper, Timedelta

from AeroViz.rawDataReader.config.supported_instruments import meta, pending, removed
from AeroViz.rawDataReader.core.console_summary import print_header, print_summary
from AeroViz.rawDataReader.script import *

from AeroViz.rawDataReader.inventory import inventory
from AeroViz.rawDataReader.qc_report import write_qc_report
from AeroViz.rawDataReader.netcdf import to_netcdf, read_netcdf
from AeroViz.rawDataReader.core.qc_code import decode_qc, QC_CODES
from AeroViz.rawDataReader.options import QC, Output, Cache, Log, Resolved, UNSET, resolve_options

__all__ = ['RawDataReader', 'inventory', 'write_qc_report', 'to_netcdf', 'read_netcdf',
           'decode_qc', 'QC_CODES', 'QC', 'Output', 'Cache', 'Log']


def _read(instrument: str, path: Path | str, *, start, end, mean_freq, fill_missing: bool,
          opts: Resolved) -> DataFrame:
    """The read itself, behind :func:`RawDataReader` once the options are resolved."""
    size_range = opts.instrument_options.get('size_range')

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

    # The configuration document: its whitelist and severities are folded into
    # the QC options the reader is built with (explicit values win); thresholds
    # and outlier windows go onto the instance afterwards.
    from AeroViz.rawDataReader.core.qc_config import load_qc_config, resolve_qc_config, apply_qc_config
    qc_opts = opts.qc
    qc_source = qc_opts.config if qc_opts is not None else None
    qc_resolved = resolve_qc_config(load_qc_config(qc_source), instrument, Path(path).name[:2])
    if qc_opts is not None:
        if qc_opts.outliers:
            qc_resolved = {**qc_resolved, 'outliers': [*(qc_resolved.get('outliers') or []),
                                                       *(list(w) for w in qc_opts.outliers)]}
        if qc_opts.ignored_status is None and qc_resolved.get('ignored_status_errors'):
            qc_opts = qc_opts.replace(ignored_status=list(qc_resolved['ignored_status_errors']))
        if qc_resolved.get('flag_severity'):
            # Name the document's own key: the caller never wrote QC(severity=...).
            invalid = {k: v for k, v in qc_resolved['flag_severity'].items() if v not in ('error', 'warning')}
            if invalid:
                raise ValueError(f"qc config: flag_severity values must be 'error' or 'warning'; got {invalid}")
            qc_opts = qc_opts.replace(severity={**qc_resolved['flag_severity'], **(qc_opts.severity or {})})

    started = time.time()
    reader_module = instrument_class_map[instrument].Reader(
        path, qc=qc_opts if qc_opts is not None else False, output=opts.output, cache=opts.cache,
        include=opts.include, instrument_options={**dict(opts.unknown), **opts.instrument_options},
        fill_missing=fill_missing, log=opts.log)
    if qc_resolved:
        apply_qc_config(reader_module, qc_resolved, source=qc_source)
    # Console: a header now, then only the progress bar; everything the read
    # logs is held back and rendered as one grouped summary afterwards — here,
    # after the reader returns, because SMPS/APS/Xact write their sidecars
    # (dN/dS/dV, stats, element reliability) after the core output. The log
    # file gets every message as it happens either way.
    quiet = not opts.log.console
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
    if 'qc' in opts.include:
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


# ---- the public call ---------------------------------------------------------

def _allowed_instrument_options(instrument: str) -> tuple | None:
    import AeroViz.rawDataReader.script as script_module
    module = getattr(script_module, instrument, None)
    reader = getattr(module, 'Reader', None)
    return tuple(reader.OPTIONS) if reader is not None else None


def RawDataReader(instrument: str,
                  path: Path | str,
                  reset: Any = UNSET,
                  qc: bool | str | Path | dict | QC = True,
                  start: datetime | str | None = None,
                  end: datetime | str | None = None,
                  mean_freq: str | None = None,
                  size_range: Any = UNSET,
                  append_stats: Any = UNSET,
                  append_diagnostics: Any = UNSET,
                  keep_qc_flag: Any = UNSET,
                  size_dist_outputs: Any = UNSET,
                  fill_missing: bool = True,
                  ignored_status_errors: Any = UNSET,
                  flag_severity: Any = UNSET,
                  qc_config: Any = UNSET,
                  output_dir: Any = UNSET,
                  output_prefix: Any = UNSET,
                  save_pkl: Any = UNSET,
                  save_intermediate_csv: Any = UNSET,
                  save_report: Any = UNSET,
                  save_csv: Any = UNSET,
                  cache_dir: Any = UNSET,
                  parse_workers: Any = UNSET,
                  output_split: Any = UNSET,
                  quiet: Any = UNSET,
                  log_level: Any = UNSET,
                  *,
                  output: Output | Path | str | dict | bool | None = None,
                  cache: Cache | str | dict | bool | None = None,
                  include: tuple[str, ...] | list[str] | str | None = None,
                  instrument_options: dict | None = None,
                  log: Log | str | dict | bool | None = None,
                  **kwargs) -> DataFrame:
    """
    Read an instrument's raw files and return the processed data.

    Parameters
    ----------
    instrument : str
        Instrument name (``'AE33'``, ``'SMPS'``, ``'TEOM'`` …).
    path : Path or str
        Folder holding the raw files.
    start, end : datetime or str, optional
        Range to return (ISO text accepted). Omit either to use the files' own
        coverage on that side. A bare end date includes that whole day.
    mean_freq : str, optional
        Averaging period (``'1h'``, ``'30min'``, ``'1D'``). Omit for the native
        resolution.
    fill_missing : bool, default True
        Pad the result to the requested range; False clamps it to what the
        files cover.
    qc : bool or QC or path or dict, default True
        ``False`` skips QC. A :class:`QC` sets the configuration document,
        rule severities, the status whitelist, outlier windows and the report
        period; a path or a config dict is shorthand for ``QC(config=...)``.
    output : Output or path or dict or False, optional
        Which files are written and where (:class:`Output`): folder, file-name
        prefix, monthly / yearly split, and the list of products. A path is
        shorthand for ``Output(dir=...)``; ``False`` writes nothing.
    cache : Cache or str or dict, optional
        What is reused from an earlier read (:class:`Cache`). A mode name is
        shorthand: ``'reuse'`` (default), ``'rebuild'``, ``'incremental'``,
        ``'append'``.
    include : tuple of str, optional
        Extra columns for the returned frame: ``'qc'`` (``QC_Code`` and
        ``QC_Valid``), ``'stats'`` (SMPS / APS summary statistics). By default
        the frame holds the measurements only.
    instrument_options : dict, optional
        Settings only some instruments have. Every reader takes ``raw_freq``
        (override the detected resolution); SMPS / APS / GRIMM take
        ``size_range``; SMPS also ``cpc_model``, ``cpc_max_conc``,
        ``min_total_conc``, ``max_total_conc``. A name the instrument does not
        take is an error.
    log : Log or str or dict or bool, optional
        What is printed, and what the log file keeps (:class:`Log`).
        ``False`` is shorthand for no console output, a level name
        (``'ERROR'``) for that level in the log file;
        ``Log(console=False, level='ERROR')`` sets both. The log file is
        written either way.

    Other Parameters
    ----------------
    reset, cache_dir, parse_workers, save_pkl
        Deprecated: use ``cache=Cache(mode=..., dir=..., workers=..., keep_pkl=...)``.
        ``reset=True`` is ``mode='rebuild'``.
    output_dir, output_prefix, output_split, save_csv, save_intermediate_csv, save_report, size_dist_outputs
        Deprecated: use ``output=Output(dir=..., prefix=..., split=..., files=...)``.
    qc_config, flag_severity, ignored_status_errors, drop_outlier_dates
        Deprecated: use ``qc=QC(config=..., severity=..., ignored_status=...,
        drop_outlier_dates=...)``. A frequency passed as ``qc='MS'`` is
        ``QC(report_freq='MS')``.
    quiet, log_level
        Deprecated: use ``log=Log(console=..., level=...)``; ``quiet=True`` is
        ``log=False``.
    keep_qc_flag, append_stats
        Deprecated: use ``include=('qc', 'stats')``.
    append_diagnostics
        Ignored. The APS diagnostics (Event 1–4, laser, flows, pressure) are
        instrument state, not an averaged product: ``qc=False`` returns the
        native-resolution raw frame, which carries them.
    size_range, raw_freq, cpc_model, cpc_max_conc, min_total_conc, max_total_conc
        Deprecated as keywords: pass them in ``instrument_options``.

    Returns
    -------
    pandas.DataFrame
        The processed data on a ``DatetimeIndex``. ``df.attrs`` carries the
        provenance, the rates, the QC rule table and the options of this call
        (``df.attrs['options']``).

    Notes
    -----
    The deprecated arguments still work and emit one ``DeprecationWarning`` per
    call that spells out the replacement. Passing both forms of the same thing
    is an error. They are removed in the next major version.

    Examples
    --------
    >>> from AeroViz import RawDataReader, QC, Output, Cache
    >>> df = RawDataReader('AE33', '/data/NZ_AE33', start='2024-01-01', end='2024-06-30',
    ...                    mean_freq='1h')
    >>> df = RawDataReader('SMPS', '/data/NZ_SMPS', mean_freq='1h',
    ...                    qc=QC(config='qc.yaml', severity={'Insufficient': 'error'}),
    ...                    output=Output(dir='out', split='month', files=('main', 'stats')),
    ...                    cache=Cache(mode='incremental', dir='/scratch/aeroviz', workers=4),
    ...                    include=('qc',),
    ...                    instrument_options={'size_range': (11.8, 593.5)})
    >>> df = RawDataReader('AE33', '/data/NZ_AE33', cache='rebuild', output=False)   # shorthand
    """
    flat = {name: value for name, value in dict(
        reset=reset, cache_dir=cache_dir, parse_workers=parse_workers, save_pkl=save_pkl,
        output_dir=output_dir, output_prefix=output_prefix, output_split=output_split, save_csv=save_csv,
        save_intermediate_csv=save_intermediate_csv, save_report=save_report,
        size_dist_outputs=size_dist_outputs, qc_config=qc_config, flag_severity=flag_severity,
        ignored_status_errors=ignored_status_errors, keep_qc_flag=keep_qc_flag, append_stats=append_stats,
        append_diagnostics=append_diagnostics, size_range=size_range, quiet=quiet,
        log_level=log_level).items() if value is not UNSET}
    opts = resolve_options(instrument, qc=qc, output=output, cache=cache, include=include,
                           instrument_options=instrument_options, log=log, flat={**flat, **kwargs})

    allowed = _allowed_instrument_options(instrument)
    if allowed is not None and set(opts.instrument_options) - set(allowed):
        raise ValueError(f"instrument_options: {instrument} does not take "
                         f"{sorted(set(opts.instrument_options) - set(allowed))}; it takes {sorted(allowed)}")

    message = opts.deprecation_message()
    if message:
        warnings.warn(message, DeprecationWarning, stacklevel=2)
    if opts.unknown:
        warnings.warn(
            f"RawDataReader: unrecognised argument(s) {sorted(k for k, _ in opts.unknown)} — passed "
            f"through unchecked today, an error in the next major version.", DeprecationWarning, stacklevel=2)

    result = _read(instrument, path, start=start, end=end, mean_freq=mean_freq, fill_missing=fill_missing,
                   opts=opts)
    if result is not None:
        result.attrs['options'] = opts.to_dict()
    return result
