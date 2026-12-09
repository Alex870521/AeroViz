"""Everything after QC: resampling, the ``df.attrs`` stamp, the report and the
product CSVs.

Part of :class:`AeroViz.rawDataReader.core.AbstractReader`, which inherits it;
not meant to be used on its own.
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime

import pandas as pd

from AeroViz.dataProcess.SizeDistr.units import FILE_UNIT_ATTR
from AeroViz.rawDataReader.core._state import ReaderState
from AeroViz.rawDataReader.core.qc_code import qc_code_table
from AeroViz.rawDataReader.core.metadata import aeroviz_version, data_coverage, stamp_attrs
from AeroViz.rawDataReader.core.report import calculate_rates, process_rates_report


class OutputMixin(ReaderState):
    def _resample(self, df: pd.DataFrame, mean_freq: str | None) -> pd.DataFrame:
        """Average ``df`` onto ``mean_freq``; a no-op when none was requested.

        ``mean()`` silently drops non-numeric columns, which is how text metadata
        (a status string, an instrument ID) vanishes between the native-resolution
        and resampled outputs. That is the right behaviour — there is no sensible
        mean of a status string — but it should not be silent, so the dropped
        columns are named in the log once.
        """
        if mean_freq is None or df.empty:
            return df

        numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
        dropped = [c for c in df.columns if c not in numeric]

        if dropped:
            shown = ', '.join(str(c) for c in dropped[:8])
            if len(dropped) > 8:
                shown += f', ... (+{len(dropped) - 8} more)'
            self.logger.info(
                f"Resampling to {mean_freq}: dropping {len(dropped)} non-numeric "
                f"column(s) with no meaningful average ({shown}). Omit mean_freq "
                f"to keep them at native resolution.")

        # Select explicitly rather than relying on `mean()` to skip them: with an
        # object column present it raises instead of dropping.
        return df[numeric].resample(mean_freq).mean().__round__(4)

    def _stamp(self, df: pd.DataFrame, start, end, *, mean_freq=None, with_qc=False) -> pd.DataFrame:
        """Attach reader metadata to ``df.attrs`` just before returning.

        Always records provenance (instrument, station, coverage, requested
        range, native frequency). When ``with_qc`` is True it additionally
        records the output frequency and the overall QC rates; the plain raw
        path (``qc=False``) gets provenance only.

        See ``core.metadata`` for why this is the single, final stamping point.
        """
        cov_start, cov_end = data_coverage(df)
        meta = dict(
            instrument=self.nam,
            station=self.path.name[:2],
            source_path=str(self.path),
            n_files=self._n_files,
            # Only when a parse cache is in use: how much of this read was reused.
            parse_cache_hits=self._parse_cache.hits if self._parse_cache else None,
            parse_cache_parsed=self._parse_cache.parsed if self._parse_cache else None,
            coverage_start=cov_start,
            coverage_end=cov_end,
            requested_start=pd.Timestamp(start) if start is not None else None,
            requested_end=pd.Timestamp(end) if end is not None else None,
            raw_freq=self._resolved_freq or self.meta.get('freq'),
            freq_mixed=self._freq_mixed,
            # [[period start, freq], ...] when resolution changes over time and
            # each period is on its own grid; None for a single native grid.
            freq_schedule=self._schedule_attr(),
            fill_missing=self.fill_missing,
            # {export unit: [files]} that had to be converted; absent when every
            # file was already in the reader's native unit.
            source_units=self._converted_units(),
            # Recorded on both branches: the raw path resamples too, so the
            # attrs must say what grid the frame is actually on.
            mean_freq=mean_freq,
            aeroviz_version=aeroviz_version(),
            processed_at=datetime.now().isoformat(timespec='seconds'),
        )
        if with_qc:
            meta.update(
                qc_applied=True,
                qc_freq=self.qc_freq,
                **(self.overall_rates or {}),
            )
            meta['qc_rules'] = self._qc_summary_rows()
            meta['qc_recent'] = self._qc_recent
            meta['qc_codes'] = qc_code_table()
            meta['status_conditions'] = self._status_conditions
            meta['qc_config'] = self._qc_config_applied
        # Drop the internal cache marker carried over from the canonical frame.
        df.attrs.pop('cache_format', None)
        df.attrs.pop('source_units_by_file', None)
        df.attrs.pop(FILE_UNIT_ATTR, None)       # per-file tag that survived concat
        return stamp_attrs(df, **meta)

    def _generate_report(self, raw_data, qc_data, qc_flag=None) -> None:
        """
        Calculate and log data quality rates for different time periods.

        Parameters
        ----------
        raw_data : pd.DataFrame
            Raw data before quality control
        qc_data : pd.DataFrame
            Data after quality control
        qc_flag : pd.Series, optional
            QC flag series indicating validity of each row

        Notes
        -----
        Calculates rates for specified QC frequency if set.
        Updates the quality report with calculated rates.
        """
        if qc_flag is not None:
            # Add blank line before rate section
            self.logger.info("")

            if self.qc_freq is not None:
                raw_data_grouped = raw_data.groupby(pd.Grouper(freq=self.qc_freq))
                qc_flag_grouped = qc_flag.groupby(pd.Grouper(freq=self.qc_freq))

                for (month, _sub_raw_data), (_, _sub_qc_flag) in zip(raw_data_grouped, qc_flag_grouped):
                    self.logger.info(
                        f"{self.logger.BLUE}Period: {_sub_raw_data.index[0].strftime('%Y-%m-%d')} ~ "
                        f"{_sub_raw_data.index[-1].strftime('%Y-%m-%d')}{self.logger.RESET}")

                    calculate_rates(self.logger, _sub_raw_data, _sub_qc_flag, with_log=True)

                # Overall rates across the whole period (for df.attrs); not re-logged
                self.overall_rates = calculate_rates(self.logger, raw_data, qc_flag, with_log=False)
            else:
                self.overall_rates = calculate_rates(self.logger, raw_data, qc_flag, with_log=True)

            # 使用 Grouper 對數據按週和月進行分組
            current_time = datetime.now()

            # 按週分組 (使用星期一作為每週的開始)
            weekly_raw_groups = raw_data.groupby(pd.Grouper(freq='W-MON', label="left", closed="left"))
            weekly_flag_groups = qc_flag.groupby(pd.Grouper(freq='W-MON', label="left", closed="left"))

            # 按月分組 (使用月初作為每月的開始)
            monthly_raw_groups = raw_data.groupby(pd.Grouper(freq='MS'))
            monthly_flag_groups = qc_flag.groupby(pd.Grouper(freq='MS'))

            # 報告基本資訊
            report_dict = {
                'startDate': qc_data.index.min().strftime('%Y/%m/%d %H:%M'),
                'endDate': qc_data.index.max().strftime('%Y/%m/%d %H:%M'),
                "report_time": current_time.strftime('%Y-%m-%d %H:%M:%S'),
                "instrument_id": f"{self.path.name[:2]}_{self.nam}",
                "instrument": self.nam,
                # Which AeroViz wrote this report: a product file read on its own
                # (synced folder, a database import) still names its program version.
                "aeroviz_version": aeroviz_version(),
            }

            # 生成報告資料
            self.report_dict = process_rates_report(
                self.logger, report_dict,
                weekly_raw_groups, monthly_raw_groups,
                weekly_flag_groups, monthly_flag_groups
            )

    # ---- L3 product files ------------------------------------------------------
    def _product_periods(self, df: pd.DataFrame) -> list:
        """Split ``df`` per ``output_split``: ``[(label, frame)]``, label None = one file."""
        if self._output_split == 'none' or df.empty or not isinstance(df.index, pd.DatetimeIndex):
            return [(None, df)]
        fmt = '%Y-%m' if self._output_split == 'month' else '%Y'
        keys = df.index.strftime(fmt)
        return [(label, df.loc[keys == label]) for label in pd.unique(keys)]

    def _with_qc_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """``df`` with ``QC_Code`` / ``QC_Valid`` appended, for a time-indexed product.

        Every table a user reads on its own gets them, so the reason a row is
        empty is in the file being looked at. For SMPS / APS that file is
        ``_stats``: the dN / dS / dV distribution files stay pure diameter
        matrices, on the same index. ``qc=False`` has no columns to add.
        """
        if self._qc_columns is None:
            return df
        return pd.concat([df, self._qc_columns.reindex(df.index)], axis=1)

    def _write_product(self, stem: str, df: pd.DataFrame) -> list:
        """Write a CSV product as one file or one per period, only when it changed.

        * ``output_split='none'``  → ``{stem}.csv``
        * ``'month'`` / ``'year'`` → ``{stem}_YYYY-MM.csv`` / ``{stem}_YYYY.csv``

        A file whose content is byte-identical to what would be written is left
        alone (not even its mtime moves): on a synced drive every write is an
        upload, and with monthly files only the current month ever changes.
        Switching layout removes the other layout's files for this stem, so the
        folder never carries the same product twice. Returns the paths written.
        """
        folder = self._output_folder
        parts = self._product_periods(df)
        period_re = re.compile(rf'^{re.escape(stem)}_\d{{4}}(-\d{{2}})?\.csv$')

        single = folder / f'{stem}.csv'
        if parts[0][0] is None:
            stale = [p for p in folder.glob(f'{stem}_*.csv') if period_re.match(p.name)]
        else:
            stale = [single] if single.exists() else []
        for p in stale:
            p.unlink()
            self.logger.debug(f"Removed {p.name} (Output(split={self._output_split!r}))")

        written = []
        for label, part in parts:
            path = single if label is None else folder / f'{stem}_{label}.csv'
            payload = part.to_csv().encode('utf-8')
            if path.exists() and hashlib.md5(path.read_bytes()).digest() == hashlib.md5(payload).digest():
                continue
            tmp = path.with_name(f'{path.stem}.{os.getpid()}.tmp')
            tmp.write_bytes(payload)
            os.replace(tmp, path)
            written.append(path)
        if written:
            self.logger.file_info(f"Saved: {', '.join(p.name for p in written)}")
        else:
            self.logger.debug(f"{stem}: unchanged, nothing written")
        return written

    @staticmethod
    def reorder_dataframe_columns(df, order_lists: list[list], keep_others: bool = False):
        """
        Reorder DataFrame columns according to specified lists.

        Parameters
        ----------
        df : pd.DataFrame
            Input DataFrame
        order_lists : list[list]
            Lists specifying column order
        keep_others : bool, default=False
            If True, keeps unspecified columns at the end

        Returns
        -------
        pd.DataFrame
            DataFrame with reordered columns
        """
        new_order = []

        for order in order_lists:
            # Only add column that exist in the DataFrame and do not add them repeatedly
            new_order.extend([col for col in order if col in df.columns and col not in new_order])

        if keep_others:
            # Add all original fields not in the new order list, keeping their original order
            new_order.extend([col for col in df.columns if col not in new_order])

        return df[new_order]
