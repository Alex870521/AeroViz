"""What the readers call from `_QC` / `_process`: building rules, checking the
status column, updating flags late, and the per-rule summary that is logged
and stamped into ``df.attrs``.

Part of :class:`AeroViz.rawDataReader.core.AbstractReader`, which inherits it;
not meant to be used on its own.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from AeroViz.rawDataReader.core._state import ReaderState
from AeroViz.rawDataReader.core.qc import QualityControl, QCFlagBuilder, ERROR, WARNING, SEVERITIES
from AeroViz.rawDataReader.core.qc_code import rule_category, rule_code
from AeroViz.rawDataReader.core.time_grid import detect_isolated_dates

FLAG_COLUMN = QCFlagBuilder.FLAG_COLUMN
INVALID_COLUMN = QCFlagBuilder.INVALID_COLUMN


class QCBookkeepingMixin(ReaderState):
    def _flag_outlier_dates(self, df: pd.DataFrame) -> pd.DataFrame:
        """Detect and warn about stray timestamps; drop them only if asked.

        A single bad row — e.g. a ``2000-01-01`` stamp in otherwise-2023 data —
        stretches the canonical native grid (built over the data's own min->max
        in ``_read_raw_files``, *before* any requested range applies) across the
        whole bogus span, inflating the cached frame to millions of NaN rows
        even when the caller only asked for 2023. Such stamps are almost always
        a source-data error, so by default we *warn and tell the user how to fix
        it* rather than silently changing their data; pass
        ``drop_outlier_dates=True`` to have them excluded automatically.
        """
        if df.empty:
            return df

        mask = detect_isolated_dates(df.index)
        if not mask.any():
            return df

        strays = pd.DatetimeIndex(df.index[mask])
        kept = pd.DatetimeIndex(df.index[~mask])
        shown = ', '.join(s.isoformat() for s in strays[:5])
        if len(strays) > 5:
            shown += f', ... (+{len(strays) - 5} more)'

        self.logger.warning(
            f"Detected {len(strays)} isolated timestamp(s) far outside the data "
            f"bulk ({kept.min()} ~ {kept.max()}): {shown}.")

        if self.qc_options is not None and self.qc_options.drop_outlier_dates:
            self.logger.warning(
                "Excluding them from the grid (QC(drop_outlier_dates=True)).")
            return df.loc[~mask]

        self.logger.warning(
            f"These are almost certainly bad timestamps in the source files. "
            f"Left as-is, the native grid will span {df.index.min()} ~ "
            f"{df.index.max()} (mostly NaN), bloating the output and cache. "
            f"Fix the timestamp(s) in the raw file, or pass qc=QC(drop_outlier_dates=True) "
            f"to drop them automatically.")
        return df

    def _outlier_process(self, _df) -> pd.DataFrame:
        """
        Process outliers in the data.

        Parameters
        ----------
        _df : pd.DataFrame
            Input DataFrame containing potential outliers

        Returns
        -------
        pd.DataFrame
            DataFrame with outliers processed

        Notes
        -----
        Implementation depends on specific instrument requirements.
        """
        outlier_file = self.path / 'outlier.json'

        windows = []
        if outlier_file.exists():
            with outlier_file.open('r', encoding='utf-8', errors='ignore') as f:
                windows += list(json.load(f).values())
        # Windows from qc_config= (see core/qc_config.py) apply on top of the file's.
        windows += list(self._config_outliers)

        # Remember which rows an operator removed: afterwards they are plain
        # NaN, indistinguishable from a gap in the record.
        outage = pd.Series(False, index=_df.index)
        for _st, _ed in windows:
            _df.loc[_st:_ed] = np.nan
            outage.loc[_st:_ed] = True
        self._outage_mask = outage if windows else None

        return _df

    @staticmethod
    def QC_control() -> QualityControl:
        return QualityControl()

    def check_status_columns(self, df: pd.DataFrame, candidates) -> list[str]:
        """Which of ``candidates`` are present, warning loudly when none are.

        ``filter_error_status`` returns all-False for a column it cannot find, so
        a renamed status column degrades to "this instrument reported no errors,
        ever" — indistinguishable from a healthy instrument. Vendors *do* rename
        it between host-software versions (SMPS AIM 10.3 vs 11.x split the same
        information across differently-named columns), so the absence has to be
        visible.

        Returns the present names so a caller can OR their masks together.
        """
        candidates = list(candidates)
        present = [c for c in candidates if c in df.columns]

        if not present:
            seen = [str(c) for c in df.columns[:12]]
            if len(df.columns) > 12:
                seen.append('...')
            self.logger.warning(
                f"No status column found — the 'Status Error' rule cannot fire for "
                f"these files, so instrument faults will pass QC unnoticed. Looked "
                f"for: {', '.join(candidates)}. Columns present: {', '.join(seen)}. "
                f"If this export dialect names it differently, add the name to the "
                f"reader's status-column list.")

        return present

    def qc_builder(self) -> QCFlagBuilder:
        """A `QCFlagBuilder` carrying this run's severity overrides.

        Readers should use this instead of `QCFlagBuilder()` directly so that
        ``QC(severity={'Insufficient': 'warning'})`` reaches their rules, so a
        rule that raises is reported through the reader's log, and so an override
        naming no rule of this instrument is rejected instead of ignored.
        """
        return QCFlagBuilder(self.qc_severity_overrides, logger=self.logger,
                             extra_flags=self.LATE_QC_FLAGS)

    def qc_severity(self, flag_name: str, default: str = ERROR) -> str:
        """Effective severity of ``flag_name`` under this run's ``flag_severity``.

        `QCFlagBuilder` resolves its own rules; this is the same lookup for the
        flags a reader raises later in ``_process``, which never reach the
        builder. Route every late flag through here — hard-coding a severity is
        what made ``Invalid AAE`` impossible to reclassify.
        """
        severity = self.qc_severity_overrides.get(flag_name, default)
        if severity not in SEVERITIES:
            raise ValueError(
                f"severity override for '{flag_name}' is {severity!r}; "
                f"expected one of {SEVERITIES}")
        return severity

    @staticmethod
    def qc_columns(df: pd.DataFrame) -> list[str]:
        """The QC bookkeeping columns present in ``df``, in a stable order.

        Readers that narrow their output to a fixed column list must carry both
        of them through — ``QC_Flag`` (the record) *and* ``QC_Invalid`` (the
        verdict the presentation layer masks on). Slicing with a hard-coded
        ``+ ['QC_Flag']`` silently drops the verdict, which would make every flag
        fatal again.
        """
        return [c for c in (FLAG_COLUMN, INVALID_COLUMN) if c in df.columns]

    def extend_qc_summary(self, summary: pd.DataFrame, df: pd.DataFrame, rule: str,
                          mask: pd.Series, description: str = '',
                          severity: str = ERROR) -> pd.DataFrame:
        """Add a `_process`-stage rule to a `_QC` summary and refresh the totals.

        `_QC` builds the summary before derived quantities exist, so a rule like
        ``Invalid AAE`` can only be counted later. The new row is inserted *above*
        the trailing ``Valid`` / ``Usable`` totals, and both totals are then
        recomputed from ``df``'s QC columns so they account for the late rule.

        Parameters
        ----------
        summary : pd.DataFrame
            The table returned by `QCFlagBuilder.get_summary`.
        df : pd.DataFrame
            The frame *after* `update_qc_flag` applied ``rule``.
        rule, mask, description, severity
            The late rule's name, boolean mask, description and severity. As in
            `update_qc_flag`, this run's ``flag_severity`` wins over ``severity``,
            so the summary reports the severity that was actually applied.
        """
        severity = self.qc_severity(rule, severity)
        total = len(df) or 1
        count = int(mask.sum())
        row = pd.DataFrame([{
            'Rule': rule,
            'Count': count,
            'Percentage': f'{count / total * 100:.1f}%',
            'Severity': severity,
            'Description': description,
        }])

        totals = summary['Rule'].isin(('Valid', 'Usable'))
        out = pd.concat([summary[~totals], row, summary[totals]], ignore_index=True)

        # Recompute the totals from the real columns rather than trusting the
        # pre-`_process` counts.
        if FLAG_COLUMN in df.columns:
            valid = int((df[FLAG_COLUMN] == 'Valid').sum())
            out.loc[out['Rule'] == 'Valid', ['Count', 'Percentage']] = [
                valid, f'{valid / total * 100:.1f}%']
        if INVALID_COLUMN in df.columns:
            # `.eq(True)` for the same reason as in `_timeIndex_process`: filling
            # an object column is the path pandas 2.2 deprecates.
            usable = int((~df[INVALID_COLUMN].eq(True)).sum())
            out.loc[out['Rule'] == 'Usable', ['Count', 'Percentage']] = [
                usable, f'{usable / total * 100:.1f}%']

        return out

    def _status_register(self, series: pd.Series) -> pd.Series:
        """The status column as integers, whichever way it was written down."""
        if self.STATUS_ENCODING == 'binary_string':
            def parse(value) -> float:
                if not isinstance(value, str):
                    return float('nan')
                bits = value.replace(' ', '').strip()
                try:
                    return int(bits, 2)
                except ValueError:
                    return float('nan')

            return series.map(parse)

        return pd.to_numeric(series, errors='coerce')

    def _status_condition_rows(self, df: pd.DataFrame) -> list[dict] | None:
        """Which status conditions actually fired, and how often.

        The ``Status Error`` rule can only say that a non-whitelisted bit was
        set — the QC verdict is a boolean, so the identity of the bit is lost
        the moment it is computed. Decoding the register here is the difference
        between "Status Error 8.3%" and "Ambient RH & Temp sensor 8.3%", which
        is the difference between knowing something is wrong and knowing what
        to go and fix.

        Counted over every row, flagged or not: a condition that fired on rows
        that survived QC is still worth seeing.

        ``percentage`` shares its denominator with ``qc_rules`` — the whole
        frame, including the empty rows that placing a sparse instrument on a
        time grid creates. That makes the two directly comparable (a consumer
        can put "Status Error 0.1%" and the condition that caused it in the same
        sentence), at the cost of looking small for a sparse reader. ``count``
        is the absolute, and is the number to trust when the grid is mostly
        padding.
        """
        if not (self.STATUS_BITS or self.STATUS_FIELDS) or self.STATUS_COLUMN not in df.columns:
            return None

        status = self._status_register(df[self.STATUS_COLUMN])
        status = status[status.notna() & (status > 0)]
        if status.empty:
            return []

        codes = status.astype('int64')
        total = len(df) or 1

        rows = []

        def add(value, name, hits, severity=None) -> None:
            count = int(hits.sum())
            if count:
                row = {'code': value, 'name': name, 'count': count,
                       'percentage': round(count / total * 100, 1)}
                if severity is not None:
                    row['severity'] = severity
                rows.append(row)

        for value, name in self.STATUS_BITS.items():
            add(value, name, (codes & value).astype(bool))
        for mask, states in self.STATUS_FIELDS.items():
            field = codes & mask
            for value, (name, severity) in states.items():
                add(value, name, field == value, severity)

        rows.sort(key=lambda row: row['count'], reverse=True)
        return rows

    def _qc_recent_summary(self, flags: pd.DataFrame, has_values: pd.Series) -> dict | None:
        """Which rules fired over the last ``RECENT_QC_HOURS`` of recorded data.

        The window ends at the last row the instrument recorded anything in, not
        at the end of the frame: a frame padded to the requested range ends in
        empty rows, and "the last 3 h were No Data" says nothing about why the
        instrument's latest readings were thrown out. Rows inside the window
        that recorded nothing still count (as ``No Data``), so the percentages
        share one denominator.

        Returns ``None`` when nothing was ever recorded or there is no flag column.
        """
        if FLAG_COLUMN not in flags or not has_values.any():
            return None
        end = has_values[has_values].index.max()
        start = end - pd.Timedelta(hours=self.RECENT_QC_HOURS)
        window = flags.loc[(flags.index > start) & (flags.index <= end)]
        summary = self._qc_summary_of(window, [self._qc_summary_final])
        rows = self._qc_summary_rows(summary)
        if rows is None:
            return None
        return {
            'hours': self.RECENT_QC_HOURS,
            'start': start.isoformat(),
            'end': end.isoformat(),
            'rows': int(window[FLAG_COLUMN].notna().sum()),
            'rules': rows,
        }

    def _qc_summary_rows(self, summary: pd.DataFrame | None = None) -> list[dict] | None:
        """The final QC summary as JSON-friendly rows, for ``df.attrs``.

        ``acquisition_rate``/``yield_rate`` say *how much* data was lost;
        these rows say *which rule* lost it. A downstream monitor holding only
        the rates can report an outage but not explain one — "all values are
        null" is a symptom, "Status Error 12%" is a cause.

        Percentages come back as floats: the summary table formats them as
        ``'12.3%'`` for the log, which is the wrong type to do arithmetic or
        thresholding on.

        ``summary`` defaults to the final table of the whole read; pass another
        (e.g. a recent window's) to convert that one.
        """
        if summary is None:
            summary = self._qc_summary_final
        if summary is None or summary.empty:
            return None

        rows = []
        for _, row in summary.iterrows():
            try:
                percentage = float(str(row.get('Percentage', '')).rstrip('%'))
            except ValueError:
                percentage = None
            rows.append({
                'rule': row['Rule'],
                'count': int(row['Count']),
                'percentage': percentage,
                'severity': row.get('Severity') or None,
                'category': rule_category(row['Rule']),
                'code': rule_code(row['Rule']) or None,
                'description': row.get('Description') or None,
            })
        return rows

    @staticmethod
    def _qc_summary_of(df: pd.DataFrame, known: list) -> pd.DataFrame | None:
        """The QC summary table recounted from a frame's ``QC_Flag`` column.

        Used when the frame holds more than the rows `_QC` just judged (an
        appended cache). ``known`` are earlier summary tables: they supply each
        rule's severity and description, and the order of the rows.
        """
        if FLAG_COLUMN not in df:
            return None
        flag = df[FLAG_COLUMN].dropna().astype(str)
        if flag.empty:
            return None
        total = len(flag)
        fired = flag[flag != 'Valid'].str.split(', ').explode().value_counts()

        info: dict = {}
        for table in known:
            if table is None or table.empty:
                continue
            for _, row in table.iterrows():
                if row['Rule'] not in ('Valid', 'Usable'):
                    info[row['Rule']] = (row.get('Severity', ''), row.get('Description', ''))
        for rule in fired.index:                       # a rule neither summary lists
            info.setdefault(rule, ('', ''))

        def line(rule, count, severity, description) -> dict:
            return {'Rule': rule, 'Count': int(count), 'Percentage': f'{count / total * 100:.1f}%',
                    'Severity': severity, 'Description': description}

        rows = [line(rule, fired.get(rule, 0), *meta) for rule, meta in info.items()]
        rows.append(line('Valid', (flag == 'Valid').sum(), '', 'Passed all QC checks'))
        if INVALID_COLUMN in df:
            usable = (~df.loc[flag.index, INVALID_COLUMN].eq(True)).sum()
        else:
            usable = (flag == 'Valid').sum()
        rows.append(line('Usable', usable, '', 'No invalidating flag — kept in the output'))
        return pd.DataFrame(rows)

    def log_qc_summary(self, summary: pd.DataFrame) -> None:
        """Log a `QCFlagBuilder.get_summary` table.

        Advisory rules are marked so it is obvious which flags kept their data.
        ``Valid`` (passed everything) and ``Usable`` (nothing invalidating) are
        both reported — they differ by the rows carrying only advisory flags.
        """
        self._qc_summary_final = summary
        self.logger.info(f"{self.nam} QC Summary:")
        for _, row in summary.iterrows():
            note = ' [advisory]' if row.get('Severity') == WARNING else ''
            self.logger.info(
                f"  {row['Rule']}: {row['Count']} ({row['Percentage']}){note}")

    def log_below_mdl(self, df: pd.DataFrame, mdl: dict, *, top: int = 10) -> pd.DataFrame:
        """Report, per column, how much of it sits below its detection limit.

        A value below the MDL is a *valid measurement of a low concentration* (or
        a non-detect), not a broken row — so this is a diagnostic, not a QC rule.
        Deliberately so: any non-``Valid`` flag NaNs the whole row in
        ``__call__``, and with tens of species/elements per row "any one below
        MDL" is true almost always, which would delete the dataset. Use this to
        see which species are near their limits, then decide per analysis.

        Parameters
        ----------
        df : pd.DataFrame
            The frame to inspect (columns not in ``mdl`` are ignored).
        mdl : dict
            ``{column: limit}``; entries whose limit is ``None`` are skipped.
        top : int, default=10
            How many of the worst-affected columns to log.

        Returns
        -------
        pd.DataFrame
            One row per column with ``below``, ``measured`` and ``percentage``,
            sorted worst-first. Empty if nothing could be evaluated.
        """
        rows = []
        for col, limit in (mdl or {}).items():
            if limit is None or col not in df.columns:
                continue
            values = pd.to_numeric(df[col], errors='coerce')
            measured = int(values.notna().sum())
            if not measured:
                continue
            below = int((values < limit).sum())
            rows.append({'column': col, 'limit': limit, 'below': below,
                         'measured': measured, 'percentage': below / measured * 100})

        if not rows:
            return pd.DataFrame(columns=['column', 'limit', 'below', 'measured', 'percentage'])

        report = (pd.DataFrame(rows)
                  .sort_values('percentage', ascending=False)
                  .reset_index(drop=True))

        self.logger.info(f"{self.nam} below detection limit (diagnostic, not flagged):")
        for _, row in report.head(top).iterrows():
            self.logger.info(
                f"  {row['column']}: {row['below']}/{row['measured']} "
                f"({row['percentage']:.1f}%) < MDL {row['limit']}")
        if len(report) > top:
            self.logger.info(f"  ... ({len(report) - top} more columns)")

        return report

    def update_qc_flag(self, df: pd.DataFrame, mask: pd.Series, flag_name: str,
                       severity: str = ERROR) -> pd.DataFrame:
        """
        Add a flag to ``QC_Flag`` for rows matching the mask, after ``_QC`` ran.

        Used by ``_process`` to flag something that can only be judged once
        derived quantities exist (e.g. ``Invalid AAE``).

        Parameters
        ----------
        df : pd.DataFrame
            DataFrame with QC_Flag column
        mask : pd.Series
            Boolean mask indicating rows to flag
        flag_name : str
            Name of the flag to add. Must appear in the reader's
            ``LATE_QC_FLAGS`` so ``flag_severity`` can name it.
        severity : {'error', 'warning'}, default='error'
            ``'error'`` also marks the rows invalid, so they are masked in the
            public output; ``'warning'`` records the flag only. This run's
            ``flag_severity`` wins over the value passed here.

        Returns
        -------
        pd.DataFrame
            DataFrame with updated ``QC_Flag`` (and ``QC_Invalid`` when the flag
            is invalidating)
        """
        severity = self.qc_severity(flag_name, severity)

        if FLAG_COLUMN not in df.columns:
            df[FLAG_COLUMN] = 'Valid'
        if INVALID_COLUMN not in df.columns:
            df[INVALID_COLUMN] = df[FLAG_COLUMN] != 'Valid'

        mask = mask.reindex(df.index).fillna(False).astype(bool)

        # For rows that are already Valid, set to flag_name
        # For rows that already have flags, append the new flag
        valid_mask = df[FLAG_COLUMN] == 'Valid'
        df.loc[mask & valid_mask, FLAG_COLUMN] = flag_name
        df.loc[mask & ~valid_mask, FLAG_COLUMN] = df.loc[mask & ~valid_mask, FLAG_COLUMN] + ', ' + flag_name

        if severity == ERROR:
            df.loc[mask, INVALID_COLUMN] = True

        return df
