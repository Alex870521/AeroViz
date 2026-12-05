# RawDataReader Usage

`RawDataReader(instrument, path, ...)` reads one instrument's folder of raw
files, applies that instrument's QC, optionally averages, and returns a
DataFrame on a regular time grid (with provenance in `df.attrs`). First time?
Start with the [Getting Started](index.md#quick-start) example, then come back
here for the parameters, outputs and common errors.

!!! note "Defaults changed in v0.3.1"
    `mean_freq` defaults to **no resampling** (native resolution), and `start` /
    `end` are optional — omit them to read the files' full coverage.

## Basic Usage

```python
from pathlib import Path
from AeroViz import RawDataReader

# Minimal: read the files' full coverage at native resolution
data = RawDataReader(
    instrument='AE33',           # Instrument type
    path=Path('/path/to/data'),  # Data path
)
```

```python
from datetime import datetime

# Bounded range with hourly averaging
data = RawDataReader(
    instrument='AE33',
    path=Path('/path/to/data'),
    start=datetime(2024, 1, 1),  # optional start time
    end=datetime(2024, 12, 31),  # optional end time
    mean_freq='1h'               # optional — resample to hourly means
)
```

## Parameter Description

!!! danger "Pass `start` / `end` as keywords"
    The third and fourth *positional* parameters are `reset` (deprecated) and
    `qc`, not `start` and `end`. `RawDataReader('AE33', path, start, end)`
    fails: the end date is taken as a QC config (`FileNotFoundError` for a
    string, `TypeError` for a datetime). Always write `start=..., end=...`.

The ones most reads need:

| Parameter | Type | Description | Default |
|-----------|------|-------------|---------|
| `instrument` | str | Instrument name (see [Supported Instruments](#supported-instruments)) | Required |
| `path` | Path / str | Data folder path | Required |
| `start` | datetime / str | Start time; omit to begin at the files' first record | `None` |
| `end` | datetime / str | End time; omit to end at the files' last record | `None` |
| `mean_freq` | str | Averaging frequency (`'1h'`, `'30min'`, `'1D'`); omit for native resolution | `None` (no resampling) |
| `qc` | bool / str / dict / `QC` | `True` apply QC; `False` return the parsed (L1) frame — no masking, no `outlier.json`, no report (`mean_freq` is still honoured); a path or dict is a [QC config](#qc-from-a-configuration-file); `QC(...)` tunes it | `True` |
| `fill_missing` | bool | `True` pads output to the requested range; `False` clamps to data coverage | `True` |
| `output` | `Output` / path / `False` | Where the files go and which are written | `path/{inst}_outputs/` |
| `cache` | `Cache` / mode name | `'reuse'` the pkl cache, `'rebuild'` from the raw files, `Cache(mode='incremental', dir=...)` (parse only new or changed files), `'append'` | `'reuse'` |
| `include` | tuple | Extra columns on the returned frame: `'qc'`, `'stats'` | `()` |
| `instrument_options` | dict | Options only some readers take, e.g. SMPS `size_range` | `None` |
| `log` | `Log` / level name / `False` | Console output and the level of the log file | console on, `'INFO'` |

??? info "Every field of the option objects"

    | Field | Type | Description | Default |
    |-------|------|-------------|---------|
    | `QC(config=)` | dict / Path / str | One document for QC decisions — reader thresholds, `ignored_status_errors`, `flag_severity`, `outliers` windows — per instrument and per station; see [QC from a configuration file](#qc-from-a-configuration-file) | `None` |
    | `QC(severity=)` | dict | Reclassify QC rules for this run, `{'Insufficient': 'error'}` / `{'Invalid AAE': 'warning'}` — see [RawDataReader Reference §2](reader-reference.md#severity-not-every-flag-is-fatal) | `None` |
    | `QC(ignored_status=)` | list | Status codes / tokens / bits that should **not** count as `Status Error` — see [RawDataReader Reference §3](reader-reference.md#3-how-a-status-judgement-is-made) | `None` |
    | `QC(outliers=)` | list of `[start, end]` | Windows to blank, on top of `outlier.json` and the config | `None` |
    | `QC(drop_outlier_dates=)` | bool | Drop stray timestamps far outside the bulk of the data instead of only warning about them | `False` |
    | `QC(report_freq=)` | str | Also report the rates per period (`'W'`, `'MS'`, `'2MS'`) | `None` |
    | `Output(dir=)` | Path / str | Where every output file goes | `path/{inst}_outputs/` |
    | `Output(prefix=)` | str | File-name prefix for the final CSV and its sidecars | `output_{inst}` |
    | `Output(split=)` | str | Layout of the CSV products: `none` (one file), `month` → `{stem}_YYYY-MM.csv`, `year` → `{stem}_YYYY.csv`. Unchanged files are not rewritten | `none` |
    | `Output(files=)` | tuple / `'all'` | Which products to write: `main` (the returned frame plus the QC columns: `{prefix}.csv`, or `{prefix}_dNdlogDp.csv` for SMPS / APS), `report` (`report.json`), `stats` (SMPS / APS), and the off-by-default `intermediate` (`_read_*_raw.csv` / `_read_*_qc.csv`), `surface`, `volume` (SMPS / APS; derived from number, ~70–80 MB each per year of 6-min scans) | all but the off-by-default ones |
    | `Cache(mode=)` | str | `reuse` the whole-frame pkl cache; `rebuild` re-reads every raw file; `incremental` re-reads the folder but parses only new or changed files, reusing the rest from `dir` (same result as `rebuild`); `append` extends the pkl cache | `reuse` |
    | `Cache(dir=)` | Path / str | Root of the per-file parse cache used by `incremental`. Local scratch path only — entries are pickles | `None` |
    | `Cache(workers=)` | int | Threads for parsing raw files; `1` = sequential. `4` suits network / synced folders. Output identical at any setting | `1` |
    | `Cache(keep_pkl=)` | bool | Write the `_read_*` pickle caches (existing ones are still read) | `True` |
    | `include=('qc',)` | — | Append two numeric columns to the returned frame saying why each row holds what it holds: `QC_Code`, a bit mask on a table shared by every instrument (`0` Valid, `1` No Data, `2` Status Error, `4` Invalid Value, …; `decode_qc` spells it out, the table is in `df.attrs['qc_codes']`), and `QC_Valid`, the share of the row's native readings that were kept (0–1). With `mean_freq` the code is the OR over the period. `output_<inst>.csv` always has both | off |
    | `include=('stats',)` | — | SMPS / APS only: append the `psd_stats` columns to the returned frame (the `_stats.csv` sidecar is written regardless) | off |
    | `Log(console=)` | bool | The terminal shows a header and progress bar during the read and one grouped summary — Files, Notes, QC, Coverage, clickable Output paths — after it; see [Terminal output](reader-reference.md#terminal-output). `False` prints nothing (the log file is still written) | `True` |
    | `Log(level=)` | str | `'DEBUG'` / `'INFO'` / `'WARNING'` / `'ERROR'` for the log file | `'INFO'` |
    | `instrument_options['size_range']` | tuple | SMPS only (accepted but ignored by APS / GRIMM): `(first_bin, last_bin)` in nm as AIM printed them — a file whose window does not match **exactly** is rejected, so pass the instrument's real endpoints, e.g. `(11.8, 593.5)` | `None` |
    | `instrument_options['raw_freq']` | str | Any reader: force the native grid instead of detecting it | `None` |
    | `instrument_options[...]` | — | SMPS: `cpc_model`, `cpc_max_conc`, `min_total_conc`, `max_total_conc` — see [SMPS](../api/instruments/particle-sizers/SMPS.md) | — |

    The APS diagnostics (Event 1–4, laser power / current, inlet pressure,
    total / sheath flow, pump voltages, temperatures) are instrument state, not
    an averaged product: `RawDataReader('APS', path, qc=False)` returns the
    native-resolution raw frame that carries them.

### Option objects: `QC`, `Output`, `Cache`, `Log`

The decisions `RawDataReader` takes are grouped into four objects, plus
`include=` and `instrument_options=`. This is the call style going forward:

```python
from AeroViz import RawDataReader, QC, Output, Cache, Log

df = RawDataReader(
    'SMPS', '/data/NZ_SMPS', start='2025-01-01', end='2025-12-31', mean_freq='1h',
    qc=QC(config='qc.yaml', severity={'Insufficient': 'error'}),
    output=Output(dir='out', split='month', files=('main', 'stats', 'report')),
    cache=Cache(mode='incremental', dir='/scratch/aeroviz', workers=4),
    include=('qc',),                                   # QC_Code / QC_Valid on the returned frame
    instrument_options={'size_range': (11.8, 593.5)},
    log=Log(console=False, level='ERROR'),             # nothing printed, errors only in the log file
)
```

| Argument | Fields | Shorthand |
|----------|--------|-----------|
| `qc=QC(...)` | `config`, `severity`, `ignored_status`, `outliers`, `drop_outlier_dates`, `report_freq` | `False` = no QC; a path or config dict = `QC(config=...)` |
| `output=Output(...)` | `dir`, `prefix`, `split` (`none`/`month`/`year`), `files` | a path = `Output(dir=...)`; `False` = write nothing |
| `cache=Cache(...)` | `mode` (`reuse`/`rebuild`/`incremental`/`append`), `dir`, `workers`, `keep_pkl` | a mode name: `cache='rebuild'` |
| `include=(...)` | `'qc'`, `'stats'` (SMPS/APS) | one name as a string |
| `log=Log(...)` | `console` (header, progress bar, summary), `level` of the log file (`DEBUG`/`INFO`/`WARNING`/`ERROR`) | `False` = no console; a level name: `log='ERROR'` |
| `instrument_options={...}` | every reader: `raw_freq`; SMPS/APS/GRIMM: `size_range`; SMPS: `cpc_model`, `cpc_max_conc`, `min_total_conc`, `max_total_conc` | — |

`Output(files=...)` names the products to write: `main` (the output CSV),
`report` (`report.json`), `intermediate` (`_read_*_raw.csv` / `_read_*_qc.csv`)
and, for SMPS / APS, `surface`, `volume`, `stats`. Their main CSV is the
number distribution, `{prefix}_dNdlogDp.csv`, so `number` names the same file
as `main`. Omitted, everything is written except `intermediate` (two large
native-resolution CSVs, a copy of the pkl cache) and `surface` / `volume`
(the number distribution times `π·d²` and `π/6·d³`). Name them, or
pass `files='all'`, when you want to see which rule judged each native row.

The objects are frozen and validated when built (`Output(files=('mian',))`
fails on that line); `obj.replace(...)` makes a changed copy, `to_dict()` /
`from_dict()` round-trip them, and the options of a read are recorded in
`df.attrs['options']`. A name an instrument does not take in
`instrument_options` is an error.

**The flat keywords are deprecated** and go away in the next major version.
They still work; a call that uses any of them emits one `DeprecationWarning`
that spells out the new form of that call. Passing both forms of the same thing
raises `TypeError`.

| Deprecated | Use |
|------------|-----|
| `reset=True` / `'incremental'` / `'append'`, `cache_dir`, `parse_workers`, `save_pkl` | `cache=Cache(mode='rebuild' / 'incremental' / 'append', dir=, workers=, keep_pkl=)` |
| `output_dir`, `output_prefix`, `output_split`, `save_csv`, `save_intermediate_csv`, `save_report`, `size_dist_outputs` | `output=Output(dir=, prefix=, split=, files=)` |
| `qc_config`, `flag_severity`, `ignored_status_errors`, `drop_outlier_dates`, `qc='MS'` | `qc=QC(config=, severity=, ignored_status=, drop_outlier_dates=, report_freq='MS')` |
| `keep_qc_flag`, `append_stats` | `include=('qc', 'stats')` |
| `quiet`, `log_level` | `log=Log(console=, level=)`; `quiet=True` is `log=False` |
| `append_diagnostics` | ignored — read the APS raw frame with `qc=False` |
| `size_range`, `raw_freq`, `cpc_model`, `cpc_max_conc`, `min_total_conc`, `max_total_conc` | `instrument_options={...}` |

An argument `RawDataReader` does not recognise used to be swallowed silently;
it now warns, and becomes an error with the same release.

### Optional date range

`start` and `end` are independent. Omit both to read everything the files
contain, or pass just one side to bound only that end:

```python
# Full coverage of the files in the folder
data = RawDataReader('AE33', path)

# Everything from a start date onwards (no upper bound)
data = RawDataReader('AE33', path, start=datetime(2024, 6, 1))

# Everything up to an end date (no lower bound)
data = RawDataReader('AE33', path, end=datetime(2024, 6, 30))
```

### Native resolution (`mean_freq`)

By default no resampling is applied and the data keeps the instrument's native
time resolution (e.g. 1 min, 5 min, 1 h). Pass `mean_freq` only when you want
averaged output:

```python
# Native resolution (default) — no resampling
data = RawDataReader('AE33', path, start=start, end=end)

# Hourly means
hourly = RawDataReader('AE33', path, start=start, end=end, mean_freq='1h')

# 30-minute means
half_hourly = RawDataReader('AE33', path, start=start, end=end, mean_freq='30min')
```

### Reading result metadata (`df.attrs`)

Every result carries provenance and coverage metadata in `df.attrs`. Because the
default `fill_missing=True` pads the frame to the *requested* range (so it may be
mostly NaN), `df.attrs['coverage_*']` is the quickest way to see what the files
**actually** contained:

```python
df = RawDataReader('AE33', path, start='2024-01-01', end='2024-12-31')

df.attrs['coverage_start']   # first row backed by real data
df.attrs['coverage_end']     # last row backed by real data (None if none in range)
df.attrs['requested_start']  # what you asked for (omitted when not given)
df.attrs['n_files']          # how many raw files were read
df.attrs['raw_freq']         # native resolution, auto-detected per file
df.attrs['total_rate']       # overall % valid (only present when qc is on)
```

| Key | When | Meaning |
|-----|------|---------|
| `instrument`, `station`, `source_path`, `n_files` | always | provenance |
| `coverage_start` / `coverage_end` | always | real data span (ignores NaN padding) |
| `requested_start` / `requested_end` | always | the range you passed (omitted when not given) |
| `raw_freq`, `freq_mixed` | always | native frequency + whether files disagreed |
| `freq_schedule` | always | `[[start, freq], ...]` when the reader kept each resolution period on its own grid (SMPS); `None` for a single grid |
| `fill_missing` | always | grid padded to the request, or clamped to coverage |
| `aeroviz_version`, `processed_at` | always | build / run stamp |
| `mean_freq` | always | output frequency (`None` = native) |
| `qc_applied`, `qc_freq` | qc on | QC mode |
| `acquisition_rate`, `yield_rate`, `total_rate` | qc on | overall rates (%) |
| `size_dist_unit` | SMPS / APS | always `'dN/dlogDp'`; checked by `SizeDist` / `psd_stats` / `merge_psd` ([Size Distribution](size_distribution.md#units-in-attrs)) |
| `source_units` | SMPS / APS, when any file was converted | `{export unit: [files]}`, e.g. `{'dN': ['…_SMPS.csv']}` |

`attrs` survive `to_pickle`/`read_pickle` and `resample` (pandas >= 2) but are
dropped by a `concat` of frames with conflicting attrs — re-stamp if you merge.

### `fill_missing`: pad vs. clamp the time grid

```python
# Default (True): pad the output to the full requested range,
# leaving NaN where the files have no data
padded = RawDataReader('AE33', path, start='2024-01-01', end='2024-12-31')

# False: clamp the grid to the data's actual coverage —
# no leading/trailing NaN rows, no mostly-empty frame from a short file
trimmed = RawDataReader(
    'AE33', path,
    start='2024-01-01', end='2024-12-31',
    fill_missing=False,
)
```

## Supported Instruments

Every reader takes the same call; only the instrument key changes. The key,
file format, native frequency and QC rules of each are in the
[instrument overview](../api/instruments/index.md).

```python
RawDataReader('AE33', path, start=start, end=end)    # also AE43, BC1054, MA350
RawDataReader('NEPH', path, start=start, end=end)    # also Aurora
RawDataReader('SMPS', path, start=start, end=end, instrument_options={'size_range': (11.8, 593.5)})  # size_range optional
RawDataReader('APS',  path, start=start, end=end)    # also GRIMM
RawDataReader('OCEC', path, start=start, end=end)    # also IGAC, Xact
RawDataReader('TEOM', path, start=start, end=end)    # also BAM1020
RawDataReader('EPA',  path, start=start, end=end)    # Taiwan EPA hourly export (big5 CSV)
```

!!! note "Not readable through `RawDataReader`"
    `VOC` and `Minion` were **removed** in v0.4.0 — `RawDataReader('VOC', ...)`
    raises `KeyError`. They are pre-aggregated exports with no raw log to
    parse: read them with pandas and go straight to the analysis functions
    (see [VOC Analysis](voc_analysis.md)). `Q-ACSM` is registered but has no
    reader yet and raises `NotImplementedError`.

## Quality Control

### QC Report

```python
from AeroViz import RawDataReader, QC

# Monthly QC report
data = RawDataReader(
    instrument='AE33',
    path=path,
    start=start,
    end=end,
    qc=QC(report_freq='1MS')  # Monthly report
)
```

Output example:
```
Period: 2024-01-01 ~ 2024-01-31
  Acquisition Rate : 100.0% (744/744 periods with data)
  Yield Rate       :  99.5% (740/744 periods passed QC)
  Total Rate       :  99.5% (740/744 valid periods)
```

The per-period block goes to the log only; `report.json` always carries a
weekly and a monthly breakdown regardless of `qc`, and the overall rates land
in `df.attrs`.

### QC from a configuration file

The thresholds a reader applies (`MAX_BC`, `MIN_TOTAL_CONC`, …) are class
constants; the whitelist, the severities and the operator-declared outlier
windows are per-call arguments or an `outlier.json` next to the raw files.
A QC config gathers all of them into one YAML (or JSON, or dict), passed as
`qc='qc.yaml'` or `QC(config=...)`, that can be
versioned and reused by a pipeline:

```yaml
# qc.yaml
defaults:                                  # every instrument
  flag_severity: {Insufficient: warning}
AE33:
  thresholds: {MAX_BC: 15000}              # upper-case reader constants only
  ignored_status_errors: [16]              # merged with the station list below
  outliers:                                # masked like outlier.json
    - ["2026-01-26 00:00", "2026-02-02 23:59"]
  stations:
    NZ: {thresholds: {MAX_BC: 9000}, ignored_status_errors: [32]}
SMPS:
  stations:
    TP: {ignored_status_errors: [Low aerosol flow, Neutralizer not active]}
```

```python
df = RawDataReader('AE33', '/data/NZ_AE33', start=start, end=end, qc='qc.yaml')
df.attrs['qc_config']      # {'source': 'qc.yaml', 'thresholds': {'MAX_BC': 9000}, ...}
```

Precedence is `defaults` < instrument < `stations[<station>]` < explicit
keyword arguments, where the station is the first two letters of the folder
name (`NZ_AE33` → `NZ`), the same rule as `df.attrs['station']`. Whitelists
accumulate across levels; thresholds, severities and outlier windows are
overridden key by key. A threshold that is not an existing upper-case constant
of that reader raises `ValueError` — a typo can never look applied. Thresholds
are set on the reader *instance*, so one process can read two stations with
different limits.

!!! note "Cached results do not re-run QC"
    `thresholds`, `ignored_status_errors` and `flag_severity` act while `_QC`
    runs. On a cache hit (the default `cache='reuse'`) the quality-controlled
    frame comes back from the pkl untouched, so after changing them read with
    `cache='rebuild'` or `Cache(mode='incremental', dir=...)`. `outliers` apply on every call, like `outlier.json`.

### Write a QC report

`write_qc_report(df, path)` renders what a read did from `df.attrs` into a
Markdown file: provenance and coverage, the overall rates, every QC rule with
its count and severity, the instrument status conditions that fired, a
month-by-month availability table computed from the frame, and the QC
configuration that was applied.

```python
from AeroViz import RawDataReader, write_qc_report

df = RawDataReader('SMPS', '/data/TP_SMPS', start=start, end=end, qc='qc.yaml')
write_qc_report(df, 'reports/TP_SMPS_2026.md')
```

### Export to NetCDF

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

df = RawDataReader('SMPS', '/data/NZ_SMPS', start=start, end=end, mean_freq='1h')
to_netcdf(df, 'NZ_SMPS_2026-01.nc', title='NZ SMPS January 2026')
same = read_netcdf('NZ_SMPS_2026-01.nc')
```

Timezone-aware indexes are written in UTC with a note on the time variable;
the readers return naive local time, which is written as is. The same file is
one `aeroviz read … --out x.nc` away from the [command line](cli.md).

### Inventory a folder before reading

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
inv = inventory('SMPS', '/data/NZ_SMPS')
inv.attrs['summary']['variants']        # {'format': {...}, 'layout': {...}, 'grid': {...}}
inv[inv['layout'] == 'columns']         # exports the parser cannot read
```

### Force Re-read

```python
# Ignore cache, re-read raw files
data = RawDataReader(
    instrument='AE33',
    path=path,
    cache='rebuild'
)
```

### Incremental Re-read (per-file parse cache)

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

## Output Files

After processing, files are generated in `{inst}_outputs/` next to the raw
data (lower-case instrument name, e.g. `ae33_outputs/`; override with
`output='folder'` or `Output(dir=...)`):

| File | Level | Description |
|------|:-----:|-------------|
| `_read_{inst}_raw.pkl` | L1 | Parsed measurement, every source column, native grid — the cache. `'intermediate'` in `Output(files=...)` adds a `.csv` copy |
| `_read_{inst}_qc.pkl` | L2 | Same frame plus `QC_Flag` / `QC_Invalid` — the only place flag and value sit side by side. `.csv` copy as above |
| `output_{inst}.csv` (SMPS / APS: `output_{inst}_dNdlogDp.csv`) | L3 | What the call returns: requested range, invalid rows NaN, resampled to `mean_freq`; ends with `QC_Code` / `QC_Valid` |
| `output_{inst}_stats.csv` | L3 | SMPS / APS only: the `psd_stats` statistics, QC-aligned |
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

## Advanced Usage

### Pin the SMPS size grid

`size_range` is an *exact-match* guard, not a filter: a file whose first and
last bins are not precisely these values is skipped (and named in the log).
Use it to keep a folder that mixes instrument configurations on one grid.

```python
smps = RawDataReader(
    instrument='SMPS',
    path=path,
    start=start,
    end=end,
    instrument_options={'size_range': (11.8, 593.5)}  # nm — the grid's real endpoints
)
```

Without it every file on the standard channel lattice is read, whatever its
window: shared channels line up and a channel a file did not measure is NaN
for its rows (see [SMPS — Size-channel lattice](../api/instruments/particle-sizers/SMPS.md#size-channel-lattice)).

### Frequency schedule

Normally a folder has one native resolution and every row is snapped to that
grid. When files disagree the most common one is used and `freq_mixed` is set.

A reader can instead opt in (`PIECEWISE_FREQ`; SMPS does) to keep **each
period on its own grid**, for instruments whose sampling period is an operator
setting that gets changed on purpose:

- each file's frequency is detected as usual; a file too short or too
  irregular to measure a period from, or one that detects as something other
  than a whole number of minutes (`362s`), takes its neighbour's;
- consecutive files with the same frequency form a period, starting at the
  first file's first timestamp;
- rows are snapped to their period's grid, and the output index is those
  grids laid end to end — so it is regular *within* a period, not overall;
- hourly completeness is judged against each period's own points per hour.

`df.attrs['freq_schedule']` records the periods; `raw_freq` keeps reporting
the most common one. Pass `instrument_options={'raw_freq': '6min'}` to force a single grid.

### Multi-instrument Integration

```python
# Read multiple instruments
ae33 = RawDataReader('AE33', path_ae33, start=start, end=end)
neph = RawDataReader('NEPH', path_neph, start=start, end=end)
smps = RawDataReader('SMPS', path_smps, start=start, end=end)

# Merge using pandas
import pandas as pd
combined = pd.concat([ae33, neph, smps], axis=1)
```

## Common Issues

### `FileNotFoundError: No files in '...' could be read`

No file in the folder matched the instrument's file pattern (e.g. `*.dat` for
AE33). Check that `path` is the folder that *contains* the raw files (not its
parent and not a file), and that the files are the instrument's own export; the
expected extension is in the [instrument overview](../api/instruments/index.md).
`inventory(instrument, path)` lists what was matched without parsing — see
[Inventory a folder before reading](#inventory-a-folder-before-reading).

### `ValueError: All files were either empty or failed to read`

Files matched, but none produced data. Open `<instrument>_outputs/<INSTRUMENT>.log`:
each file that failed has an `Error reading <file>` line with the reason. The
usual causes are a different export format than the reader expects (wrong
instrument key, or a vendor-software version the reader does not know), files
that only contain a header, and for SMPS a `size_range` that does not match the
file's grid (see below).

### `KeyError: Instrument name '...' is not valid`

The instrument key is not recognised. Check the exact spelling against the
[supported list](../api/instruments/index.md) (note the hyphen in `Q-ACSM`).
`VOC` and `Minion` raise a different `KeyError` on purpose — they were removed
from the reader; `Q-ACSM` raises `NotImplementedError`.

### `size_range` raised an error

`size_range` is only accepted for `SMPS`, `APS` and `GRIMM` (anything else
raises `ValueError`), and the values are validated: SMPS within 1–1000 nm, APS
within 500–20 000 nm. For SMPS it is an *exact-match* guard on the file's first
and last bin — see [Pin the SMPS size grid](#pin-the-smps-size-grid) — so a
range that passes validation but does not match the grid rejects every file and
the read fails with "All files were either empty or failed to read". APS and
GRIMM accept the argument but do not act on it.

### My SMPS / APS frame has no `total_num` (or other statistic) columns

That is intentional: the reader returns the dN/dlogDp matrix (diameters as
columns). Derive statistics with `psd_stats(df)['other']`, read the
`_stats.csv` sidecar written next to the output, or pass `include=('stats',)` —
see [Size Distribution](size_distribution.md#common-issues) before you do.

### The frame is huge and mostly NaN

With `fill_missing=True` (default) the grid is padded to the full requested
`[start, end]`. Use `df.attrs['coverage_start'] / ['coverage_end']` to see what
the files actually contained, or pass `fill_missing=False` to clamp the grid to
real coverage — see [`fill_missing`](#fill_missing-pad-vs-clamp-the-time-grid).

### Insufficient Memory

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

## Related Topics

- [API Reference](../api/RawDataReader/index.md)
- [Supported Instruments List](../api/instruments/index.md)
