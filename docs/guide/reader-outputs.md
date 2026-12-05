# Output Files, Export and Cache

What a read writes next to the data, how to export it, how to look at a folder
before reading it, and when the cache is reused or rebuilt.

## Output Files

After processing, files are generated in `{inst}_outputs/` next to the raw
data (lower-case instrument name, e.g. `ae33_outputs/`; override with
`output='folder'` or `Output(dir=...)`):

| File | Level | Description |
|------|:-----:|-------------|
| `_read_{inst}_raw.pkl` | L1 | Parsed measurement, every source column, native grid — the cache. `'intermediate'` in `Output(files=...)` adds a `.csv` copy |
| `_read_{inst}_qc.pkl` | L2 | Same frame plus `QC_Flag` / `QC_Invalid` — the only place flag and value sit side by side. `.csv` copy as above |
| `output_{inst}.csv` (SMPS / APS: `output_{inst}_dNdlogDp.csv`) | L3 | What the call returns: requested range, invalid rows NaN, resampled to `mean_freq`; ends with `QC_Code` / `QC_Valid` (SMPS / APS: a pure diameter matrix, the two columns are in `_stats.csv`) |
| `output_{inst}_stats.csv` | L3 | SMPS / APS only: the `psd_stats` statistics, QC-aligned, row for row with the distribution files; ends with `QC_Code` / `QC_Valid` |
| `output_{inst}_dSdlogDp.csv` / `_dVdlogDp.csv` (only with `Output(files=...)` naming `surface` / `volume`, or `'all'`) | L3 | SMPS / APS only: the surface and volume weightings of the main CSV |
| `report.json` | L3 | Acquisition / yield / total rates per period plus an up/down timeline |
| `{inst}.log` | — | Processing log: parse warnings, dropped files, QC summary. Appended to on every read and capped at 5 MB (the previous 5 MB is kept as `{inst}.log.1`) |

**Split products.** `Output(split='month')` (or `'year'`) writes
`output_{inst}_2026-10.csv`, `output_{inst}_dNdlogDp_2026-10.csv`, … — one
file per period present in the output, with `report.json` kept whole. Every
CSV product is written only when its content changed, whichever layout you
use, so a synced folder re-uploads the current period and nothing else.

`Output(prefix=...)` renames the `output_{inst}` stem (and the sidecars with it);
`Output(files=...)` picks the files and `Cache(keep_pkl=False)` drops the
pickles. See [Data Levels (L0–L3)](data-levels.md) for what each
level may contain.

## Export to NetCDF

`to_netcdf(df, path)` writes a reader result as a CF-style NetCDF file
(`pip install AeroViz[netcdf]` for xarray + netCDF4). Everything in
`df.attrs` — provenance, coverage, native frequency, QC rates, the applied QC
configuration — becomes a global attribute, so the file explains itself
without the session that made it. Float-named columns (a size distribution)
become a `(time, diameter)` variable `dN_dlogDp`; other columns become
`(time,)` variables with units where known and the original name in
`long_name` (`BB(%)` is stored as `BB`). `read_netcdf(path)` brings it back
with the attrs restored.

```python
from AeroViz import RawDataReader, to_netcdf, read_netcdf

df = RawDataReader('SMPS', '/data/XX_SMPS', start=start, end=end, mean_freq='1h')
to_netcdf(df, 'XX_SMPS_2026-01.nc', title='XX SMPS January 2026')
same = read_netcdf('XX_SMPS_2026-01.nc')
```

Timezone-aware indexes are written in UTC with a note on the time variable;
the readers return naive local time, which is written as is. The same file is
one `aeroviz read … --out x.nc` away from the [command line](cli.md).

## Inventory a folder before reading

`inventory(instrument, path)` lists what is in a folder without parsing it —
size, mtime, whether the reader's glob would pick each file up, the date in
the file name, and what the first lines reveal (SMPS: AIM version, row- or
column-oriented layout, bin grid; AE33: backfill dumps; OCEC: results files
with no samples). `df.attrs['summary']` has the totals and the variant counts.
Use it on an archive you did not collect yourself: a column-oriented SMPS
export, a second bin grid, or a stray backfill file are visible here and
silent in a read.

```python
from AeroViz import inventory
inv = inventory('SMPS', '/data/XX_SMPS')
inv.attrs['summary']['variants']        # {'format': {...}, 'layout': {...}, 'grid': {...}}
inv[inv['layout'] == 'columns']         # exports the parser cannot read
```

## Force Re-read

```python
# Ignore cache, re-read raw files
data = RawDataReader(
    instrument='AE33',
    path=path,
    cache='rebuild'
)
```

## Incremental Re-read (per-file parse cache)

A folder that only grows — a station uploading one file a day — does not need
its whole history parsed again to pick up the new file. With a cache folder,
`Cache(mode='incremental', dir=...)` parses only files that are new or changed and loads the
rest from the cache; QC, gridding and resampling still run on the full series,
so the frame is identical to a `cache='rebuild'` read.

```python
from AeroViz import RawDataReader, Cache

data = RawDataReader('SMPS', path, mean_freq='6min',
                     cache=Cache(mode='incremental', dir='/scratch/aeroviz'))
data.attrs['parse_cache_hits'], data.attrs['parse_cache_parsed']   # e.g. (168, 1)
```

The cache lives under `{dir}/{INSTRUMENT}/{source-folder hash}/`, one
pickle per raw file, keyed by file name, size, mtime, reader and AeroViz
version. A re-uploaded file is parsed again; a deleted file's entry is pruned;
upgrading AeroViz invalidates everything once. `Cache(mode='rebuild', dir=...)` rebuilds the cache
for that folder. Keep `dir` on a local disk you own (not a synced or
shared folder) — the entries are pickles.
