import numpy as np

from AeroViz.dataProcess.SizeDistr._size_dist import bin_widths
from pandas import to_datetime, to_numeric, read_table, Series
from pandas import DataFrame

from AeroViz.rawDataReader.core import AbstractReader, QCRule, WARNING
from AeroViz.rawDataReader.script._size_dist_output import finalize_size_dist, wanted_outputs
from AeroViz.dataProcess.SizeDistr.units import (
    DN_DLOGDP, FILE_UNIT_ATTR, parse_export_unit, to_dndlogdp)


class Reader(AbstractReader):
    """APS (Aerodynamic Particle Sizer) Data Reader

    A specialized reader for APS data files, which measure particle size distributions
    in the range of 542-1981 nm (aerodynamic diameter).

    See ``docs/api/instruments/particle-sizers/APS.md`` for usage and
    ``docs/guide/reader-reference.md`` for the
    file layout, status codes and QC rules.
    """
    nam = 'APS'

    # =========================================================================
    # QC Thresholds
    # =========================================================================
    # See the note in SMPS: completeness is a fraction of the detected
    # frequency's expected points, not a fixed count.
    MIN_TOTAL_CONC = 1  # Minimum total concentration (#/cm³)
    MAX_TOTAL_CONC = 700  # Maximum total concentration (#/cm³)
    # Event 4 (time of flight out of range) per scan. Normally ~0; a fault that
    # leaves the status flags clean sends it to thousands per scan and fakes a
    # > 5 µm tail (FS 2026-11: 250–300k per scan, > 5 µm median 0.2 -> 60).
    # Same limit as the aero-web health check's error level.
    MAX_EVENT4 = 100

    # Status Flags column name
    STATUS_COLUMN = 'Status Flags'
    # All zeros status means no error
    STATUS_OK = '0000 0000 0000 0000'

    #: The status column is a space-grouped bit string, not a number.
    STATUS_ENCODING = 'binary_string'

    #: Named conditions in the status register, `{decimal: name}` (TSI RF
    #: command). Was `ERROR_STATES`, keyed by bit *position* — a shape and a
    #: name shared with the aethalometers' `ERROR_STATES`, which is a list of
    #: codes the QC layer actually consumes. This one never reached QC (the
    #: `filter_error_status` call passes no `error_codes`; every non-whitelisted
    #: bit is an error), so it was documentation wearing a config's name. Under
    #: the shared key it feeds `_status_condition_rows` and becomes live.
    STATUS_BITS = {
        1 << 0: 'Laser fault',
        1 << 1: 'Total Flow out of range',
        1 << 2: 'Sheath Flow out of range',
        1 << 3: 'Excessive sample concentration',
        1 << 4: 'Accumulator clipped',
        1 << 5: 'Autocal failed',
        1 << 6: 'Internal temperature < 10°C',
        1 << 7: 'Internal temperature > 40°C',
        1 << 8: 'Detector voltage out of range',
        # bit 9 reserved (unused)
    }

    # Date formats observed across the corpus, tried in order. The first
    # non-all-NaN result wins and is logged so a future firmware that
    # introduces a third shape surfaces a warning instead of silently
    # producing an empty frame.
    DATE_FORMATS = ['%m/%d/%y %H:%M:%S', '%m/%d/%Y %H:%M:%S']

    # Expected APS bin grid (TSI Model 3321/3320 factory-fixed) — used as a
    # sanity tripwire. An 8-year × 4-station audit of 1485 files showed zero
    # drift, but a future firmware change WOULD trigger the same NaN-poison
    # concat bug we fixed in SMPS. Loud warning, no rejection.
    EXPECTED_BIN_GRID = (0.542, 19.81, 51)  # (min nm, max nm, count)
    # AIM writes the export unit into this column on every row.
    UNIT_COLUMN = 'Aerodynamic Diameter'

    #: Per-scan instrument diagnostics carried next to the distribution. QC
    #: never masks them (they are how a fault is seen), they are not part of
    #: the returned PSD matrix by default, and they go to ``{prefix}_diagnostics``
    #: (``append_diagnostics=True`` also appends them to the returned frame).
    #: Event 1 = single peak, Event 3 = coincidence, Event 4 = time of flight
    #: out of range (normally ~0; a high count fakes a > 5 µm tail with every
    #: other diagnostic normal). Event 2 is not exported; it is the scan's
    #: total of counted particles, rebuilt from the bins in ``_raw_reader``.
    DIAGNOSTIC_COLUMNS = (
        'Event 1', 'Event 2', 'Event 3', 'Event 4', 'Dead Time',
        'Laser Power', 'Laser Current',
        'Avalanch Photo Diode Voltage', 'Avalanch Photo Diode Temperature',
        'Inlet Pressure', 'Total Flow', 'Sheath Flow',
        'Total Pump Voltage', 'Sheath Pump Voltage', 'Box Temperature',
    )
    # Event 2 from a dN/dlogDp export: counts = dN/dlogDp × dlogDp × sampled
    # volume, with dlogDp = 1/32 (32 channels per decade), a 1 L/min aerosol
    # flow and the `<0.523` channel 8 channels wide. Checked against a Raw
    # Counts export of the same scans (ratio 0.99998).
    UNDERSIZE_BIN = '<0.523'
    UNDERSIZE_WIDTH = 8
    AEROSOL_FLOW_CM3_S = 1000 / 60
    BINS_PER_DECADE = 32

    def __call__(self, start=None, end=None, mean_freq=None):
        """Return the dN/dlogDp distribution; write S/V + a stats sidecar.

        The parent pipeline produces the QC-applied, resampled dN/dlogDp frame
        (diameters in µm as columns) and stamps ``df.attrs``. We then write the
        number / surface / volume distributions and a QC-aligned statistics file
        next to the main output. Pass ``append_stats=True`` to also append the
        statistics columns to the returned frame (default keeps it a clean PSD
        matrix for ``psd_stats`` / ``merge_psd`` / ``SizeDist``).
        """
        dist = super().__call__(start, end, mean_freq)
        diagnostics = self._diagnostics_output(dist, mean_freq)
        out = finalize_size_dist(self, dist, unit='um')
        if diagnostics is None:
            return out
        if 'diagnostics' in wanted_outputs(self.kwargs):
            self._write_product(f'{self._output_prefix}_diagnostics', diagnostics)
        if self.kwargs.get('append_diagnostics', False):
            from pandas import concat
            joined = concat([out, diagnostics], axis=1)
            joined.attrs = dict(out.attrs)
            return joined
        return out

    def _run(self, user_start, user_end) -> tuple:
        # Keep the diagnostics from the raw frame: it is unmasked (a scan the
        # QC rejects is exactly the one whose diagnostics matter) and comes
        # back from the cache too, where `_raw_reader` / `_process` never run.
        f_raw, f_qc = super()._run(user_start, user_end)
        cols = [c for c in self.DIAGNOSTIC_COLUMNS if c in f_raw]
        self._diagnostics = f_raw[cols].apply(to_numeric, errors='coerce') if cols else None
        return f_raw, f_qc

    def _diagnostics_output(self, dist, mean_freq):
        """The diagnostics on the returned frame's time grid, or None.

        ``qc=False`` returns the raw frame, which already carries them.
        """
        diag = getattr(self, '_diagnostics', None)
        if not self.qc or diag is None or diag.empty:
            return None
        return self._resample(diag, mean_freq).reindex(dist.index).round(4)

    def _raw_reader(self, file) -> DataFrame | None:
        """Read and parse raw APS data files.

        Returns all columns from the raw file. Column selection is deferred
        to _QC() and _process() stages.

        Handles files with multiple concatenated headers (when multiple APS export
        files are merged into one). Header rows are identified and filtered out.
        """
        import csv

        preamble: dict = {}  # e.g. Density, needed to convert a mass-weighted export

        def find_header_row(file_obj, delimiter):
            csv_reader = csv.reader(file_obj, delimiter=delimiter)
            for skip, row in enumerate(csv_reader):
                if row and row[0] == 'Sample #':
                    return skip
                if len(row) >= 2 and row[0].strip() and row[1].strip():
                    preamble.setdefault(row[0].strip(), row[1].strip())
            raise ValueError("Header row not found")

        def parse_date(df, date_format):
            if 'Date' in df.columns and 'Start Time' in df.columns:
                return to_datetime(df['Date'] + ' ' + df['Start Time'], format=date_format, errors='coerce')
            else:
                raise ValueError("Expected date columns not found")

        with open(file, 'r', encoding='utf-8', errors='ignore') as f:
            delimiter = '\t'

            skip = find_header_row(f, delimiter)
            f.seek(0)

            _df = read_table(f, sep=delimiter, skiprows=skip, low_memory=False)

            # Some APS exports come transposed: `Sample #` lives as a row
            # rather than a column header. Try the rotation; raise with the
            # original cause attached (instead of swallowing it) so a future
            # third layout doesn't hide behind a misleading NotImplementedError.
            if 'Date' not in _df.columns:
                try:
                    _df = _df.set_index('Sample #').T
                    _df.columns.name = None
                    _df = _df.reset_index(drop=True)
                except (KeyError, AttributeError, ValueError) as exc:
                    self.logger.error(
                        f"{file.name}: missing `Date` column AND transpose "
                        f"fallback failed ({type(exc).__name__}: {exc}). "
                        f"Cols seen: {list(_df.columns[:8])}...")
                    raise NotImplementedError(
                        f"Unsupported APS data layout in {file.name}") from exc

            # Parse date — log which format won so a third shape surfaces early.
            used_fmt = None
            for date_format in self.DATE_FORMATS:
                _time_index = parse_date(_df, date_format)
                if not _time_index.isna().all():
                    used_fmt = date_format
                    break
                self.logger.debug(
                    f"{file.name}: date format {date_format!r} matched nothing, trying next")
            if used_fmt is None:
                raise ValueError(
                    f"{file.name}: none of the known date formats matched "
                    f"({self.DATE_FORMATS}). Add the new format to DATE_FORMATS.")
            else:
                self.logger.debug(f"{file.name}: parsed dates using format {used_fmt!r}")

            # Set time index
            _df.index = _time_index
            _df.index.name = 'time'
            _df = _df.loc[_df.index.dropna().copy()]

            # The `Aerodynamic Diameter` column carries each row's export unit.
            # Every downstream step treats the bins as dN/dlogDp. dN, dS, dV and
            # dM (per dlogDp or per channel) convert exactly and are converted
            # below; Raw Counts, %dN or a corrupted cell cannot, so those rows
            # are dropped with a warning and a file with none left is skipped.
            # Checked on dated rows only: a merged export repeats its header
            # mid-file.
            row_unit = None
            if self.UNIT_COLUMN in _df.columns:
                row_unit = _df[self.UNIT_COLUMN].astype(str).str.strip()
                parsed = {u: parse_export_unit(u) for u in row_unit.unique()}
                bad = row_unit.map(lambda u: parsed[u] is None)
                if bad.any():
                    found = ', '.join(f'{u} ×{n}' for u, n in row_unit[bad].value_counts().items())
                    if bad.all():
                        self.logger.warning(
                            f"{file.name}: exported as {found}, which cannot be converted "
                            f"to {DN_DLOGDP}; skipped. Re-export it from AIM as {DN_DLOGDP}.",
                            group='unit_skipped', item=file.name, detail=found)
                        return None
                    self.logger.warning(
                        f"{file.name}: dropped {int(bad.sum())} of {len(row_unit)} rows "
                        f"that cannot be converted to {DN_DLOGDP} ({found}).",
                        group='rows_dropped', item=file.name,
                        detail=f'{int(bad.sum())}/{len(row_unit)} rows ({found})')
                    keep = ~bad.to_numpy()
                    _df, row_unit = _df.loc[keep], row_unit[keep]

            # Identify size bin columns (numeric, in APS range 0.5-20 μm)
            numeric_cols = []
            for col in _df.columns:
                col_str = str(col).strip()
                try:
                    val = float(col_str)
                    if 0.5 <= val <= 20:
                        numeric_cols.append(col)
                except (ValueError, TypeError):
                    pass
            numeric_cols.sort(key=lambda x: float(str(x).strip()))

            # Bin-grid sanity tripwire: TSI Model 3321/3320 has factory-fixed
            # 51 channels (0.542-19.81 µm). An 8-year audit across 4 stations
            # showed zero drift, but firmware change would trigger the same
            # NaN-poison concat bug we fixed in SMPS — warn loudly so the
            # operator can investigate before silent data loss.
            if numeric_cols:
                exp_min, exp_max, exp_n = self.EXPECTED_BIN_GRID
                actual_min = round(float(str(numeric_cols[0]).strip()), 3)
                actual_max = round(float(str(numeric_cols[-1]).strip()), 3)
                actual_n = len(numeric_cols)
                if (actual_min, actual_max, actual_n) != (exp_min, exp_max, exp_n):
                    self.logger.warning(
                        f"{file.name}: APS bin grid deviates from expected. "
                        f"Got ({actual_min}, {actual_max}, {actual_n} bins), "
                        f"expected {self.EXPECTED_BIN_GRID}. If this is a real "
                        f"firmware change, concat with other files will create "
                        f"NaN-poisoned columns — see SMPS `_partition_compatible_scans`.")

            # Rename size bin columns to float values
            bin_rename = {col: round(float(str(col).strip()), 4) for col in numeric_cols}
            _df = _df.rename(columns=bin_rename)

            # Drop columns already consumed for the time index
            index_cols = ['Date', 'Start Time', 'Sample #', 'Aerodynamic Diameter']
            _df = _df.drop(columns=[c for c in index_cols if c in _df.columns], errors='ignore')

            keep = ~_df.index.duplicated() & _df.index.notna()
            _df = _df.loc[keep]

            # Convert the rows that are not already dN/dlogDp, unit by unit, and
            # record what the file held (per-file attrs ride along through the
            # parse cache).
            labels = [DN_DLOGDP]
            if row_unit is not None:
                row_unit = row_unit[keep]
                bins = list(bin_rename.values())
                labels = sorted(row_unit.unique())
                density = to_numeric(preamble.get('Density'), errors='coerce')
                if any(label != DN_DLOGDP for label in labels):
                    # A transposed export parses its bins as strings; numbers
                    # are needed before converted values can be written back.
                    _df[bins] = _df[bins].apply(to_numeric, errors='coerce')
                for label in labels:
                    if label == DN_DLOGDP:
                        continue
                    export_unit = parse_export_unit(label)
                    if export_unit is None:     # rows with an unreadable unit were dropped above
                        continue
                    rows = (row_unit == label).to_numpy()
                    _df.loc[rows, bins] = to_dndlogdp(
                        _df.loc[rows, bins], export_unit, dp_unit='um',
                        density=density if density == density else None)
                    self.logger.info(
                        f"{file.name}: converted {int(rows.sum())} rows from {label} to {DN_DLOGDP}",
                        group='converted', item=file.name, detail=label)
            _df.attrs[FILE_UNIT_ATTR] = ', '.join(labels)
            _df['Event 2'] = self._event2(
                _df, list(bin_rename.values()), row_unit,
                to_numeric(preamble.get('Sample Time'), errors='coerce'))
            return _df

    def _event2(self, df, bins, row_unit, seconds):
        """Counted particles per scan, from the dN/dlogDp bins (NaN if unknown).

        Only rows exported as dN/dlogDp: a converted row's `<0.523` channel is
        still in its original unit.
        """
        nan = Series(np.nan, index=df.index)
        if not bins or not seconds == seconds or seconds <= 0:
            return nan
        values = df[bins].apply(to_numeric, errors='coerce').sum(axis=1, min_count=1)
        if self.UNDERSIZE_BIN in df:
            under = to_numeric(df[self.UNDERSIZE_BIN], errors='coerce') * self.UNDERSIZE_WIDTH
            values = values.add(under, fill_value=0)
        counts = (values * seconds * self.AEROSOL_FLOW_CM3_S / self.BINS_PER_DECADE).round()
        if row_unit is not None:
            counts[(row_unit != DN_DLOGDP).to_numpy()] = np.nan
        return counts

    def _QC(self, _df) -> DataFrame:
        """
        Perform quality control on APS data.

        QC Rules Applied
        ----------------
        1. Status Error   : Non-zero status flags indicate instrument error
        2. Insufficient   : Less than 5 measurements per hour
        3. Invalid Number Conc : Total number concentration outside valid range (1-700 #/cm³)
        4. Event 4 High   : Event 4 (time of flight out of range) > MAX_EVENT4 per scan
        """
        _df = _df.copy()
        _index = _df.index.copy()

        # Filter to numeric columns only (exclude Status Flags)
        numeric_cols = [col for col in _df.columns if isinstance(col, (int, float))]
        df_numeric = _df[numeric_cols]

        # Total number concentration = sum of dN = sum(dN/dlogDp x dlogDp).
        #
        # `np.log` (natural) was used here until 2026-09-09 where the data is
        # dN/dlog10Dp, inflating every total by ln(10) = 2.303x. That matters
        # more for APS than for SMPS because the range is tight: a
        # `MAX_TOTAL_CONC` of 700 was really 304 /cm3, so valid high-loading
        # scans were being rejected. Now per-bin (`bin_widths`) rather than a
        # single mean step.
        dlogDp = bin_widths(df_numeric.columns.to_numpy(float))
        total_conc = (df_numeric * dlogDp).sum(axis=1, min_count=1)

        # Warn if the status column is missing: `filter_error_status` would
        # otherwise report "no errors" for a renamed column.
        self.check_status_columns(_df, [self.STATUS_COLUMN])

        # Build QC rules declaratively
        qc = self.qc_builder()

        qc.add_rules([
            QCRule(
                name='Status Error',
                condition=lambda df: self.QC_control().filter_error_status(
                    _df, status_column=self.STATUS_COLUMN, status_type='binary_string',
                    ignored_values=self.kwargs.get('ignored_status_errors')
                ),
                description='Non-zero status flags indicate instrument error'
            ),
            QCRule(
                name='Insufficient',
                condition=lambda df: self.QC_control().hourly_completeness_QC(
                    df[df_numeric.columns], freq=self._resolved_freq or self.meta['freq']
                ),
                description='Less than 50% hourly data completeness',
                # Representativeness, not validity: the readings in a sparse
                # hour are fine, it is an average over that hour that would
                # misrepresent it. Users were losing the head and tail of
                # every read to this. Promote it per run with
                # flag_severity={'Insufficient': 'error'}.
                severity=WARNING,
            ),
            QCRule(
                name='Invalid Number Conc',
                condition=lambda df, tc=total_conc: Series(
                    (tc < self.MIN_TOTAL_CONC) | (tc > self.MAX_TOTAL_CONC),
                    index=df.index
                ).fillna(True),
                description=f'Total number concentration outside valid range ({self.MIN_TOTAL_CONC}-{self.MAX_TOTAL_CONC} #/cm³)'
            ),
            QCRule(
                name='Event 4 High',
                condition=self._event4_high,
                description=f'Event 4 (time of flight out of range) > {self.MAX_EVENT4} per scan; '
                            f'the > 5 µm bins are fake'
            ),
        ])

        # Apply all QC rules
        df_qc = qc.apply(_df)

        # Store QC summary for combined output in _process()
        self._qc_summary = qc.get_summary(df_qc)

        return df_qc.reindex(_index)

    def _event4_high(self, df):
        """Scans whose Event 4 exceeds ``MAX_EVENT4``.

        A file without the column (older exports) never fires; a scan with no
        value does not either.
        """
        if 'Event 4' not in df:
            return Series(False, index=df.index)
        return to_numeric(df['Event 4'], errors='coerce') > self.MAX_EVENT4

    def _process(self, _df) -> DataFrame:
        """Return the QC'd dN/dlogDp size bins (plus ``QC_Flag``).

        The size distribution itself is the canonical APS product. Summary
        statistics (total per size cut, GMD / GSD / mode) and the surface and
        volume distributions are *derived* quantities — compute them on demand
        with :func:`AeroViz.psd_stats` / :func:`AeroViz.psd_distributions`
        rather than baking them into the reader output. This keeps the reader's
        return type a plain dN/dlogDp DataFrame (diameters in µm as columns),
        which is exactly what ``psd_stats`` / ``merge_psd`` / ``SizeDist`` consume.
        """
        _index = _df.index.copy()

        bin_cols = [col for col in _df.columns if isinstance(col, (int, float))]

        # Log the QC summary collected in _QC()
        if getattr(self, '_qc_summary', None) is not None:
            self.log_qc_summary(self._qc_summary)

        # Keep only the size bins + QC bookkeeping (drop the raw status column)
        return _df[bin_cols + self.qc_columns(_df)].reindex(_index)
