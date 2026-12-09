"""What the pieces of :class:`AeroViz.rawDataReader.core.AbstractReader` share.

`AbstractReader` is assembled from three mixins (`_ingest`, `_qc_bookkeeping`,
`_output`). They all work on the same reader instance, so this class names the
state and the hooks they reach across to. It declares; it does not define:
every attribute here is assigned by ``AbstractReader`` (in ``__init__`` or as a
class attribute), and the declarations only tell a reader of the code, and the
type checker, what a mixin may rely on.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pandas as pd

from AeroViz.rawDataReader.core.logger import ReaderLogger
from AeroViz.rawDataReader.core.parse_cache import ParseCache
from AeroViz.rawDataReader.options import QC, Output, Cache, Log


class ReaderState:
    # --- identity and configuration -------------------------------------
    nam: str
    path: Path
    meta: dict
    logger: ReaderLogger
    qc_options: QC | None
    output: Output
    cache: Cache
    include: tuple
    options: dict
    quiet: bool
    log: Log

    @property
    def ignored_status(self) -> list | None:
        """Statuses the caller asked not to count as a status error."""
        chosen = self.qc_options.ignored_status if self.qc_options is not None else None
        return list(chosen) if chosen is not None else None

    # --- class-level switches a reader may override ----------------------
    PIECEWISE_FREQ: bool
    LATE_QC_FLAGS: tuple[str, ...]
    STATUS_BITS: dict[int, str]
    STATUS_FIELDS: dict[int, dict[int, tuple[str, str]]]
    STATUS_COLUMN: str
    STATUS_ENCODING: str

    # --- how this run was asked to behave --------------------------------
    reset: bool
    append: bool
    qc_freq: str | None
    raw_freq: str | None
    fill_missing: bool
    qc_severity_overrides: dict
    save_pkl: bool
    save_intermediate_csv: bool

    # --- parsing ---------------------------------------------------------
    _parse_cache: ParseCache | None
    _rebuild_parse_cache: bool
    _parse_workers: int
    _n_files: int | None
    _resolved_freq: str | None
    _freq_mixed: bool
    _freq_schedule: list | None
    _source_units: dict
    _empty_files: list

    # --- QC --------------------------------------------------------------
    _config_outliers: list
    _qc_config_applied: dict | None
    _status_conditions: Any
    _qc_summary_final: Any
    _qc_recent: dict | None
    RECENT_QC_HOURS: int
    _qc_columns: pd.DataFrame | None
    _outage_mask: pd.Series | None
    overall_rates: dict | None
    report_dict: dict

    # --- files written ---------------------------------------------------
    _output_folder: Path
    _output_split: str
    pkl_nam: Path
    csv_nam: Path
    pkl_nam_raw: Path
    csv_nam_raw: Path
    csv_out: Path
    MAIN_SUFFIX: str

    _with_qc_columns: Callable[..., Any]

    # --- hooks defined on AbstractReader or on the concrete reader -------
    _raw_reader: Callable[..., Any]
    _QC: Callable[..., Any]
    _process: Callable[..., Any]
    _timeIndex_process: Callable[..., Any]
    _schedule_attr: Callable[..., Any]

    # --- methods one mixin borrows from another --------------------------
    _flag_outlier_dates: Callable[..., Any]
    _qc_summary_rows: Callable[..., Any]
    _qc_summary_of: Callable[..., Any]
    _qc_recent_summary: Callable[..., Any]
    _converted_units: Callable[..., Any]
