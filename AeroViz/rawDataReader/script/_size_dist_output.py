"""Shared output handling for size-distribution readers (SMPS, APS).

The canonical reader return value is the ``dN/dlogDp`` distribution — a
DataFrame whose columns are particle diameters. After the parent pipeline
produces that (QC-applied, resampled) frame, :func:`finalize_size_dist`:

* writes the surface / volume distributions next to the main CSV
  (``{prefix}_dSdlogDp.csv`` / ``_dVdlogDp.csv``). The number distribution is
  the main CSV itself, ``{prefix}_dNdlogDp.csv``, written by the reader core
  with the QC columns;
* computes QC-aligned summary statistics with :func:`AeroViz.psd_stats` and
  writes them to ``{prefix}_stats.csv``;
* optionally appends those statistics to the returned frame when the caller
  passed ``append_stats=True`` (default ``False`` keeps the return value a
  clean diameter-indexed PSD matrix that ``psd_stats`` / ``merge_psd`` /
  ``SizeDist`` can consume directly).

Both ``dS/dlogDp`` and ``dV/dlogDp`` are derived from ``dN/dlogDp``:
``dS = π·d²·dN`` and ``dV = (π/6)·d³·dN``. Which files are written is chosen
with ``Output(files=...)``. For a year of 6-minute
scans the surface and volume files are ~70–80 MB each and carry no information
the number file does not, so a pipeline that only stores ``dN/dlogDp`` can ask
for ``('main', 'stats')`` and skip two writes.
"""
import numpy as np

#: Names accepted by ``size_dist_outputs``.
SIZE_DIST_OUTPUTS = ('number', 'surface', 'volume', 'stats')


def wanted_outputs(output) -> set:
    """The size-distribution products ``output`` (an ``Output``) asks for."""
    chosen = output.size_dist_files
    return set(SIZE_DIST_OUTPUTS) if chosen is None else set(chosen)


def _diameter_columns(df) -> list:
    """Diameter (float-labelled) columns, i.e. the size bins."""
    return [c for c in df.columns if isinstance(c, (int, float))]


def finalize_size_dist(reader, dist, *, unit):
    """Persist N/S/V distributions + a stats sidecar; optionally append stats.

    Parameters
    ----------
    reader : AbstractReader
        The reader instance (supplies output paths, logger and the options).
    dist : pandas.DataFrame
        The ``dN/dlogDp`` frame returned by the parent ``__call__`` (diameters
        as columns; may also carry a status column on the ``qc=False`` path).
    unit : {'nm', 'um'}
        Diameter unit of the columns (SMPS → nm, APS → um); passed to
        ``psd_stats`` so weighted statistics use the right scale.

    Returns
    -------
    pandas.DataFrame
        ``dist`` unchanged, or with the statistics columns appended when the
        caller requested ``append_stats=True``.

    Notes
    -----
    Nothing is written when the reader runs with ``qc=False``.
    """
    from AeroViz.size import psd_stats
    from AeroViz.dataProcess.SizeDistr.units import DN_DLOGDP, UNIT_ATTR

    # The readers convert every supported export to dN/dlogDp while parsing,
    # so this is what the returned frame is in; `source_units` (stamped by the
    # reader core) says what any converted files were originally.
    dist.attrs[UNIT_ATTR] = DN_DLOGDP

    bins = dist[_diameter_columns(dist)]
    # No rows or no diameter columns: nothing to describe. A frame whose rows
    # are all empty is different — QC rejected every scan, and the files are
    # still written (empty rows, with the QC columns saying why) so a consumer
    # never reads an older file in place of this result.
    if bins.empty:
        return dist

    prefix = reader._output_prefix
    dp = np.asarray(bins.columns, dtype=float)
    # A `qc=False` read returns the raw frame and writes no product: these
    # file names belong to the QC'd distribution, and an un-QC'd one written
    # over them would be taken for it. The statistics can still be appended.
    wanted = wanted_outputs(reader.output) if reader.qc else set()
    append_stats = 'stats' in reader.include

    # Number / surface / volume distributions (dX/dlogDp) — only the ones asked for
    # Each product goes through the reader's writer: output_split layout and
    # "unchanged → don't rewrite" apply to the sidecars exactly as to the main CSV.
    # The number distribution is the reader's main CSV (`MAIN_SUFFIX`), written
    # by the core with the QC columns: it is not written a second time here.
    if 'surface' in wanted:
        reader._write_product(f'{prefix}_dSdlogDp', (bins * np.pi * dp ** 2).round(4))
    if 'volume' in wanted:
        reader._write_product(f'{prefix}_dVdlogDp', (bins * np.pi * dp ** 3 / 6).round(4))

    if 'stats' not in wanted and not append_stats:
        return dist

    # QC-aligned summary statistics (the frame is already QC-masked + resampled)
    try:
        stats = psd_stats(bins, unit=unit,
                          bin_range=(float(dp.min()), float(dp.max())))['other']
    except Exception as e:  # statistics are a convenience — never fail the read
        reader.logger.warning(f"Could not compute statistics sidecar: {e}")
        return dist

    if 'stats' in wanted:
        reader._write_product(f'{prefix}_stats', reader._with_qc_columns(stats.round(4)))

    if append_stats:
        from pandas import concat
        out = concat([bins, stats], axis=1)
        out.attrs = dict(dist.attrs)
        return out

    return dist
