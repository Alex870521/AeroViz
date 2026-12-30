"""Finding the raw files, parsing them (through the per-file cache when one is
configured), and the pickle / CSV intermediates of a read.

Part of :class:`AeroViz.rawDataReader.core.AbstractReader`, which inherits it;
not meant to be used on its own.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from pathlib import Path

import pandas as pd
from rich.console import Console
from rich.progress import Progress, TextColumn, BarColumn, SpinnerColumn, TaskProgressColumn

from AeroViz.dataProcess.SizeDistr.units import DN_DLOGDP, FILE_UNIT_ATTR
from AeroViz.rawDataReader.config.supported_instruments import is_side_file
from AeroViz.rawDataReader.core._state import ReaderState
from AeroViz.rawDataReader.core.qc import QCFlagBuilder
from AeroViz.rawDataReader.core.time_grid import (
    detect_freq, resolve_freq, freq_is_reliable, build_freq_schedule)

FLAG_COLUMN = QCFlagBuilder.FLAG_COLUMN
INVALID_COLUMN = QCFlagBuilder.INVALID_COLUMN


# Bumped when the cached pkl layout/semantics change. v2 = canonical frames
# (snapped to native grid over the files' own coverage, NOT padded to a
# requested range) carrying parse provenance in df.attrs. Pre-v2 pkls (padded,
# no marker) are treated as stale and re-parsed.
# Bumped to 3 when QC gained flag severity: the cached QC frame now carries a
# `QC_Invalid` verdict column alongside `QC_Flag`. A version-2 pickle has no
# verdict, so it is re-parsed rather than silently treated as all-invalidating.
# Bumped to 4 when the Angstrom exponents were fixed: `AAE`/`SAE` are now
# positive, `abs_550` / extrapolated `sca_*` were being computed with an inverted
# exponent, and MAX_AAE was relaxed 2.0 -> 3.0. A version-3 pickle holds both the
# wrong values and the old QC verdict, so it is re-parsed rather than served.
# Bumped to 5 when SMPS/APS started converting non-dN/dlogDp exports (and
# recording `source_units`): a version-4 pickle holds them unconverted.
# Bumped to 6 when SMPS bins took canonical lattice labels and a reader could
# keep a frequency schedule: a version-5 pickle has neither `freq_schedule`
# nor, for AIM 11.x folders, the labels the current code would give.
# Bumped to 7 when APS raw frames gained `Event 2` (served as diagnostics): a
# version-6 pickle has no such column.
# Bumped to 8 when APS QC gained `Event 4 High`: a version-7 pickle (0.6.0)
# holds QC verdicts without it.
# Bumped to 10 when the EPA `Negative` rule stopped covering air temperature:
# a version-9 pickle holds rows blanked for a sub-zero reading.
# Bumped to 11 when SMPS bins above an impactor D50 became NaN (they were the
# 0 AIM writes there) and QC gained `Impactor Cutoff`.
# Bumped to 12 when TEOM moved its sign tests from the row to the hour
# (`Below Hourly Limit`, `Hourly NV > Total` replace `Non-positive`, `NV > Total`):
# a version-11 pickle holds 6-minute rows blanked for detection-limit noise.
# Bumped to 13 when files came to be read in name order and `_row_rank` decided
# which of several rows for one time step is kept, and Xact came to average the
# samples of an hour: a version-12 pickle may hold whichever row the file system
# happened to list first.
# Bumped to 14 when the OCEC and BAM1020 `Spike` rules came to flag only isolated
# samples: a version-13 pickle holds up to a third of the samples as invalid.
# Bumped to 15 when TEOM gained `No Output` and `Held Step`: a version-14 pickle
# keeps start-up zeros and the shelf between two spikes as valid rows.
CACHE_FORMAT = 15



class FileIngestMixin(ReaderState):
    # ---- per-file parse cache hooks (see core/parse_cache.py) ----------------
    def _parse_cache_salt(self) -> str:
        """Parse-affecting options, folded into the cache key so a changed option
        invalidates cached per-file frames. Default: none of them matter."""
        return ''

    def _collect_parse_meta(self) -> dict:
        """Side information ``_raw_reader`` gathered while parsing (stored with
        the cached frame). Default: nothing. SMPS records its CPC detector fields."""
        return {}

    def _apply_parse_meta(self, meta: dict) -> None:
        """Restore what ``_collect_parse_meta`` saved, on a cache hit."""
        return None

    def _partition_compatible_scans(self, df_list: list, files: list) -> list:
        """Drop frames whose scan schema differs from the dominant group.

        Default is a no-op — overridden by readers (currently SMPS) where the
        same instrument can export at *different* size-bin grids depending on
        the host software version (AIM 10.3 .TXT vs AIM 11.x .CSV). The outer
        join inside ``pd.concat`` happily concatenates frames with disjoint
        columns, but the NaN holes break per-bin completeness QC. The
        well-defined repair is to treat each grid as its own scan: keep the
        majority group, drop the minority and tell the user which files were
        skipped so they can re-run them in isolation if they want both.

        ``df_list`` and ``files`` are aligned and contain only successfully
        parsed entries.
        """
        return df_list

    def _save_data(self, raw_data: pd.DataFrame, qc_data: pd.DataFrame) -> None:
        """
        Save processed data to files.

        Parameters
        ----------
        raw_data : pd.DataFrame
            Raw data to save
        qc_data : pd.DataFrame
            Quality controlled data to save

        Notes
        -----
        Saves data in both pickle and CSV formats.
        """
        try:
            if self.save_pkl:
                raw_data.to_pickle(self.pkl_nam_raw)
                qc_data.to_pickle(self.pkl_nam)
            if self.save_intermediate_csv:
                raw_data.to_csv(self.csv_nam_raw)
                qc_data.to_csv(self.csv_nam)

        except Exception as e:
            raise IOError(f"Error saving data. {e}")

    @contextmanager
    def progress_reading(self, files: list) -> Generator:
        """
        Context manager for tracking file reading progress.

        Parameters
        ----------
        files : list
            List of files to process

        Yields
        ------
        Progress
            Progress bar object for tracking

        Notes
        -----
        Uses rich library for progress display.
        """
        if self.quiet:
            # Quiet mode: no progress bar, just yield a dummy progress/task
            yield None, None
            return

        # Create message temporary storage and replace logger method
        logs: dict[str, list] = {level: [] for level in ['info', 'warning', 'error']}
        original = {level: getattr(self.logger, level) for level in logs}

        # Keep the notice keywords (group=, item=, ...) with each held message.
        for level, msgs in logs.items():
            setattr(self.logger, level, lambda msg, _msgs=msgs, **notice: _msgs.append((msg, notice)))

        try:
            with Progress(
                    SpinnerColumn(finished_text="✓"),
                    BarColumn(bar_width=25, complete_style="green", finished_style="bright_green"),
                    TaskProgressColumn(style="bold", text_format="[bright_green]{task.percentage:>3.0f}%"),
                    TextColumn("{task.description}", style="bold blue"),
                    TextColumn("{task.fields[filename]}", style="bold blue"),
                    console=Console(force_terminal=True, color_system="auto", width=120),
                    expand=False
            ) as progress:
                task = progress.add_task(f"Reading {self.nam} files:", total=len(files), filename="")
                yield progress, task
        finally:
            # Restore logger method and output message
            for level, msgs in logs.items():
                setattr(self.logger, level, original[level])
                for msg, notice in msgs:
                    original[level](msg, **notice)

    def _read_raw_files(self) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
        """Parse every raw file in the folder into the (raw, qc) frames.

        find the files → parse each → resolve one time grid → merge onto it →
        judge. Each step is its own method below.

        Returns
        -------
        tuple[pd.DataFrame | None, pd.DataFrame | None]
            The parsed frame, and the same rows after ``_QC`` and ``_process``
            (still carrying the QC bookkeeping columns).
        """
        files = self._find_raw_files()
        self._n_files = len(files)
        results = self._parse_files(files)
        df_list, parsed_files, per_file_freq = self._collect_parsed(files, results)
        df_list = self._resolve_grid(df_list, parsed_files, per_file_freq)
        raw_data = self._merge_parsed(df_list)
        return raw_data, self._judge(raw_data)

    def _find_raw_files(self) -> list[Path]:
        """The raw files matching the instrument's patterns, minus our own outputs.

        In file-name order: ``glob`` lists a folder in whatever order the file
        system keeps it, and where two files hold the same time step the earlier
        file wins, so an unsorted list let the result change with the disk the
        folder was copied to.
        """
        own = {self.csv_out.name, self.csv_nam.name, self.csv_nam_raw.name,
               f'{self.nam}.log', f'{self.nam}.log.1'}
        files = sorted({f
                        for file_pattern in self.meta['pattern']
                        for pattern in {file_pattern.lower(), file_pattern.upper(), file_pattern}
                        for f in self.path.glob(pattern)
                        if f.name not in own and not is_side_file(f.name, self.nam)},
                       key=lambda f: f.name)

        if not files:
            raise FileNotFoundError(f"No files in '{self.path}' could be read. Please check the current path.")
        return files

    def _parse_files(self, files: list) -> list[tuple]:
        """``(df | None, error | None)`` per file, in the order of ``files``."""
        cache = self._parse_cache
        use_cache = cache is not None and not self._rebuild_parse_cache

        def parse_one(file) -> tuple:
            """One file → (df | None, error | None). Runs on a worker thread when
            parse_workers > 1, so it only touches the cache (locked) and the
            reader's per-file hooks."""
            try:
                # Cache hit = this file's parsed frame from an earlier run with
                # the same name/size/mtime/version. Miss = parse, then store.
                df = cache.load(file) if (use_cache and cache is not None) else None
                if df is not None:
                    self._apply_parse_meta(df.attrs.get('parse_meta') or {})
                else:
                    df = self._raw_reader(file)
                    if cache is not None and df is not None and not df.empty:
                        cache.store(file, df, meta=self._collect_parse_meta() or None)
                return df, None
            except Exception as e:
                return None, e

        # Parse (optionally in parallel), then merge strictly in file order so the
        # result does not depend on which thread finished first.
        results = []
        with self.progress_reading(files) as (progress, task):
            if self._parse_workers > 1 and len(files) > 1:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=self._parse_workers) as pool:
                    futures = [pool.submit(parse_one, f) for f in files]
                    for file, fut in zip(files, futures):
                        results.append(fut.result())
                        if progress is not None:
                            progress.update(task, advance=1, filename=file.name)
            else:
                for file in files:
                    if progress is not None:
                        progress.update(task, advance=1, filename=file.name)
                    results.append(parse_one(file))
        return results

    def _collect_parsed(self, files: list, results: list) -> tuple[list, list, dict]:
        """Sort the parse results into usable frames, errors and empty files.

        Returns the frames, the files they came from (aligned with them) and
        each file's detected native frequency.
        """
        df_list = []
        parsed_files = []  # kept aligned with df_list for _partition_compatible_scans
        per_file_freq = {}

        for file, (df, err) in zip(files, results):
            if err is not None:
                self.logger.error(f"Error reading {file.name}: {err}", group='read_error',
                                  item=file.name, detail=f'{type(err).__name__}: {str(err)[:120]}')
            elif df is not None and not df.empty:
                df_list.append(df)
                parsed_files.append(file)
                # Detect each file's native resolution before they are merged,
                # so a mixed-resolution batch can be flagged.
                per_file_freq[file.name] = detect_freq(df.index)
                # Size-distribution readers record on each per-file frame the
                # unit that file was exported in (and converted from).
                if df.attrs.get(FILE_UNIT_ATTR):
                    self._source_units[file.name] = df.attrs[FILE_UNIT_ATTR]
            else:
                self._empty_files.append(file.name)
                self.logger.debug(f"File {file.name} produced an empty DataFrame or None.")

        cache = self._parse_cache
        if cache is not None:
            # Entries whose raw file vanished or changed are dead weight.
            removed = cache.prune()
            self.logger.info(
                f"Parse cache: {cache.hits} reused, {cache.parsed} parsed"
                + (f", {removed} stale entries removed" if removed else "")
                + f" ({cache.dir})")

        if not df_list:
            raise ValueError("\033[41m\033[97mAll files were either empty or failed to read.\033[0m")
        return df_list, parsed_files, per_file_freq

    def _resolve_grid(self, df_list: list, parsed_files: list, per_file_freq: dict) -> list:
        """Settle the time grid (``_resolved_freq``, ``_freq_mixed``,
        ``_freq_schedule``) and return the frames that belong on it."""
        # Resolve one grid frequency from the per-file detections (logger is
        # restored here, so a mixed-resolution warning surfaces normally).
        self._resolved_freq, self._freq_mixed = resolve_freq(
            per_file_freq,
            override=self.raw_freq,
            fallback=self.meta.get('freq'),
            logger=self.logger,
            piecewise=self.PIECEWISE_FREQ,
        )

        # Drop files that belong to an incompatible scan group before they can
        # contaminate the concat (default no-op; SMPS overrides). Two AIM
        # versions of the same instrument produce different bin grids, and an
        # outer-join concat fills the mismatched columns with NaN — which
        # silently fails downstream completeness QC. Isolation up front is
        # cleaner than trying to reconcile after the fact.
        df_list = self._partition_compatible_scans(df_list, parsed_files)

        # A reader that opts in keeps each resolution period on its own grid
        # instead of forcing the most common one onto all of them.
        self._freq_schedule = None
        if self._freq_mixed and self.PIECEWISE_FREQ and not self.raw_freq:
            # From the files that survived the partition: a dropped file must
            # not open a period.
            schedule = build_freq_schedule([
                (df.index.min(), detect_freq(df.index), freq_is_reliable(df.index))
                for df in df_list])
            if schedule and len(schedule) > 1:
                self._freq_schedule = schedule
                self.logger.info(
                    'Frequency schedule: ' + ', '.join(
                        f'{freq} from {start:%Y-%m-%d %H:%M}' for start, freq in schedule),
                    group='freq_schedule')
            elif schedule:
                # Every reliable file agrees; the disagreement came only from
                # files too short to measure a period from.
                self._resolved_freq = schedule[0][1]
        return df_list

    def _row_rank(self, df: pd.DataFrame) -> pd.Series | None:
        """Which row to keep when several fall in one time step: lowest wins.

        ``None`` (the default) means the rows are equals and the first one, in
        file-name order, is kept. A reader overrides this when the rows can
        differ in kind, such as a good and a faulty unit.
        NaN ranks last.
        """
        return None

    def _drop_outranked(self, df: pd.DataFrame, freq: str) -> pd.DataFrame:
        """Drop the rows that share a ``freq`` bin with a better-ranked one.

        Judged per bin rather than per timestamp because that is where rows
        compete: two units logging 1 s apart only meet on the native grid.
        """
        rank = self._row_rank(df)
        if rank is None or df.empty:
            return df
        rank = rank.fillna(float('inf')).to_numpy()
        bins = pd.DatetimeIndex(df.index).round(freq)
        keep = rank == pd.Series(rank).groupby(bins).transform('min').to_numpy()
        if not keep.all():
            self.logger.info(f"{int((~keep).sum())} rows dropped: another row for the same "
                             f"{freq} step is preferred (see `_row_rank`).")
        return df.loc[keep]

    def _combine_rows(self, df: pd.DataFrame) -> pd.DataFrame:
        """One row per timestamp out of the concatenated files: the best-ranked
        (`_row_rank`), then the first by file name. Xact averages instead."""
        df = self._drop_outranked(df, self._resolved_freq or self.meta['freq'])
        return df.groupby(level=0).first()

    def _merge_parsed(self, df_list: list) -> pd.DataFrame:
        """One frame out of the per-file frames: on the native grid, numeric
        where it can be, text columns kept as text."""
        raw_data = self._combine_rows(pd.concat(df_list, axis=0))

        # Warn about stray timestamps (e.g. a single year-2000 row in 2023 data)
        # that would otherwise stretch the canonical native grid across a bogus
        # span; only dropped when the caller opts in via drop_outlier_dates=True.
        raw_data = self._flag_outlier_dates(raw_data)

        if self.nam in ['SMPS', 'APS', 'GRIMM']:
            # Separate numeric and non-numeric columns
            numeric_cols = []
            non_numeric_cols = []
            for col in raw_data.columns:
                try:
                    float(col)
                    numeric_cols.append(col)
                except (ValueError, TypeError):
                    non_numeric_cols.append(col)

            # Sort only numeric columns by their float value
            numeric_cols_sorted = sorted(numeric_cols, key=lambda x: float(x))

            # Reorder: numeric columns first (sorted), then non-numeric columns
            raw_data = raw_data[numeric_cols_sorted + non_numeric_cols]

        raw_data = self._timeIndex_process(raw_data)

        # Smart to_numeric: preserve truly non-numeric (text) columns
        _preserved_text = {}
        for col in raw_data.select_dtypes(include=['object', 'string']).columns:
            converted = pd.to_numeric(raw_data[col], errors='coerce')
            if converted.isna().all() and raw_data[col].notna().any():
                _preserved_text[col] = raw_data[col].copy()

        raw_data = raw_data.apply(pd.to_numeric, errors='coerce').copy(deep=True)

        for col, data in _preserved_text.items():
            raw_data[col] = data
        return raw_data

    def _judge(self, raw_data: pd.DataFrame) -> pd.DataFrame:
        """``_QC`` then ``_process`` on a copy of the raw frame."""
        # Perform QC processing (raw data quality checks only)
        qc_data = self._QC(raw_data.copy(deep=True))

        # Perform processing (calculate derived parameters + validate)
        qc_data = self._process(qc_data)

        # Coerce measurements to numeric, leaving the QC bookkeeping columns alone
        # (`QC_Flag` is text, `QC_Invalid` is boolean — to_numeric would turn the
        # latter into 0/1 and lose the dtype the mask relies on).
        qc_meta_columns = [c for c in (FLAG_COLUMN, INVALID_COLUMN) if c in qc_data.columns]
        if qc_meta_columns:
            numeric_columns = [c for c in qc_data.select_dtypes(exclude=['object', 'string']).columns
                               if c not in qc_meta_columns]
            qc_data[numeric_columns] = qc_data[numeric_columns].apply(pd.to_numeric, errors='coerce')
        else:
            qc_data = qc_data.apply(pd.to_numeric, errors='coerce')

        # Make a deep copy to ensure data integrity
        return qc_data.copy(deep=True)

    def _load_or_parse(self) -> tuple[pd.DataFrame, pd.DataFrame]:
        """
        Return the canonical parsed (raw, qc) frames, using the pkl cache when
        it exists and is current.

        Canonical = snapped to the native grid over the files' own coverage,
        NOT padded to any requested range. Parse provenance (``n_files``,
        ``raw_freq``, ``freq_mixed``) is persisted in ``df.attrs`` so a cache
        hit restores it onto ``self``. The requested range / ``fill_missing``
        is applied later, in ``_run``.
        """
        cache_exists = self.pkl_nam_raw.exists() and self.pkl_nam.exists() and not self.reset

        if cache_exists:
            raw = pd.read_pickle(self.pkl_nam_raw)
            qc = pd.read_pickle(self.pkl_nam)

            if self._cache_is_current(raw) and self._cache_is_current(qc):
                self.logger.info_box(f"Reading {self.nam} PICKLE")
                self._restore_parse_meta(raw)
                self._restore_qc_summary(qc)

                if not self.append:
                    return raw, qc

                self.logger.info_box(f"Appending new {self.nam} data")
                cached_summary = self._qc_summary_final
                raw_new, qc_new = self._read_raw_files()
                raw = self._timeIndex_process(raw, append_df=raw_new)
                qc = self._timeIndex_process(qc, append_df=qc_new)
                # `_QC` just summarised the files it read; the frame now also
                # holds what the cache had. Count the rules over all of it.
                self._qc_summary_final = self._qc_summary_of(
                    qc, [cached_summary, self._qc_summary_final])
                self._stamp_parse_meta(raw)
                self._stamp_parse_meta(qc)
                self._save_data(raw, qc)
                return raw, qc

            self.logger.warning(
                f"{self.nam} cache is an older format; re-reading raw data.")

        # Fresh parse — produces canonical frames (gridded over their own span)
        self.logger.info_box(f"Reading {self.nam} RAW DATA")
        raw, qc = self._read_raw_files()
        self._stamp_parse_meta(raw)
        self._stamp_parse_meta(qc)
        self._save_data(raw, qc)
        return raw, qc

    def _cache_is_current(self, df: pd.DataFrame) -> bool:
        """True if the cached frame was written by the current cache format."""
        return df.attrs.get('cache_format') == CACHE_FORMAT

    def _stamp_parse_meta(self, df: pd.DataFrame) -> None:
        """Persist parse provenance into df.attrs so it survives the pkl cache."""
        df.attrs['cache_format'] = CACHE_FORMAT
        df.attrs['n_files'] = self._n_files
        df.attrs['raw_freq'] = self._resolved_freq
        df.attrs['freq_mixed'] = self._freq_mixed
        df.attrs['freq_schedule'] = self._schedule_attr()
        df.attrs['source_units_by_file'] = dict(self._source_units)
        # The QC summary only exists after `_QC` has run, which a cache hit
        # skips — without this the rule table vanished from `df.attrs` and the
        # console on every read but the first.
        summary = self._qc_summary_final
        df.attrs['qc_summary'] = None if summary is None else summary.to_dict('records')

    def _restore_parse_meta(self, df: pd.DataFrame) -> None:
        """Pull parse provenance off a cached frame back onto self (cache hit)."""
        self._n_files = df.attrs.get('n_files')
        self._resolved_freq = df.attrs.get('raw_freq')
        self._freq_mixed = df.attrs.get('freq_mixed', False)
        self._freq_schedule = [(pd.Timestamp(start), freq)
                               for start, freq in (df.attrs.get('freq_schedule') or [])] or None
        self._source_units = dict(df.attrs.get('source_units_by_file') or {})

    def _restore_qc_summary(self, df: pd.DataFrame) -> None:
        """Put the cached QC summary table back on self (cache hit)."""
        records = df.attrs.get('qc_summary')
        self._qc_summary_final = pd.DataFrame(records) if records else None

    def _converted_units(self) -> dict | None:
        """``{export unit: [files]}`` for files that were not in dN/dlogDp, or
        ``None`` when nothing had to be converted (or the reader has no unit)."""
        converted: dict = {}
        for name, unit in sorted(self._source_units.items()):
            if unit != DN_DLOGDP:
                converted.setdefault(unit, []).append(name)
        return converted or None
