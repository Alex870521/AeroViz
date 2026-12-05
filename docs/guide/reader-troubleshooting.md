# Common Errors

The messages people meet first, what each one means and what to do.

## `FileNotFoundError: No files in '...' could be read`

No file in the folder matched the instrument's file pattern (e.g. `*.dat` for
AE33). Check that `path` is the folder that *contains* the raw files (not its
parent and not a file), and that the files are the instrument's own export; the
expected extension is in the [instrument overview](../api/instruments/index.md).
`inventory(instrument, path)` lists what was matched without parsing — see
[Inventory a folder before reading](reader-outputs.md#inventory-a-folder-before-reading).

## `ValueError: All files were either empty or failed to read`

Files matched, but none produced data. Open `<instrument>_outputs/<INSTRUMENT>.log`:
each file that failed has an `Error reading <file>` line with the reason. The
usual causes are a different export format than the reader expects (wrong
instrument key, or a vendor-software version the reader does not know), files
that only contain a header, and for SMPS a `size_range` that does not match the
file's grid (see [`size_range` raised an error](#size_range-raised-an-error)).

## `KeyError: Instrument name '...' is not valid`

The instrument key is not recognised. Check the exact spelling against the
[supported list](../api/instruments/index.md) (note the hyphen in `Q-ACSM`).
`VOC` and `Minion` raise a different `KeyError` on purpose — they were removed
from the reader; `Q-ACSM` raises `NotImplementedError`.

## `size_range` raised an error

`size_range` is only accepted for `SMPS`, `APS` and `GRIMM` (anything else
raises `ValueError`), and the values are validated: SMPS within 1–1000 nm, APS
within 500–20 000 nm. For SMPS it is an *exact-match* guard on the file's first
and last bin — see [Pin the SMPS size grid](rawdatareader.md#pin-the-smps-size-grid) — so a
range that passes validation but does not match the grid rejects every file and
the read fails with "All files were either empty or failed to read". APS and
GRIMM accept the argument but do not act on it.

## My SMPS / APS frame has no `total_num` (or other statistic) columns

That is intentional: the reader returns the dN/dlogDp matrix (diameters as
columns). Derive statistics with `psd_stats(df)['other']`, read the
`_stats.csv` sidecar written next to the output, or pass `include=('stats',)` —
see [Size Distribution](size_distribution.md#common-issues) before you do.

## The frame is huge and mostly NaN

With `fill_missing=True` (default) the grid is padded to the full requested
`[start, end]`. Use `df.attrs['coverage_start'] / ['coverage_end']` to see what
the files actually contained, or pass `fill_missing=False` to clamp the grid to
real coverage — see [`fill_missing`](rawdatareader.md#fill_missing-pad-vs-clamp-the-time-grid).

## Insufficient Memory

For large datasets, read in segments:

```python
# Read by month. A midnight `end` is promoted to 23:59:59 of that day, so
# step back one second from the next month's first day to avoid overlap.
from datetime import timedelta

for month in range(1, 13):
    start = datetime(2024, month, 1)
    nxt = datetime(2025, 1, 1) if month == 12 else datetime(2024, month + 1, 1)
    data = RawDataReader('AE33', path, start=start, end=nxt - timedelta(seconds=1))
    # Process...
```
