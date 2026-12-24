# AeroViz - AI Usage Guide

AeroViz is an aerosol data processing and visualization toolkit for air quality research.

## Quick Start

```python
from AeroViz import RawDataReader

# Read instrument data with automatic QC
df = RawDataReader(
    instrument='AE33',          # Instrument name
    path='/path/to/data',       # Data directory
    start='2024-01-01',         # Start date
    end='2024-12-31',           # End date
    mean_freq='1h',             # Output frequency
    qc=True                     # Apply quality control
)
```

## Supported Instruments

### Black Carbon Monitors
- **AE33** / **AE43**: Aethalometer - BC at 7 wavelengths (370-950nm)
- **BC1054**: Black carbon monitor
- **MA350**: MicroAeth portable BC monitor

### Size Distribution
- **SMPS**: Scanning Mobility Particle Sizer (10-1000nm)
- **APS**: Aerodynamic Particle Sizer (0.5-20μm)
- **GRIMM**: Optical particle counter

### Mass Concentration
- **TEOM**: Tapered Element Oscillating Microbalance
- **BAM1020**: Beta Attenuation Monitor

### Optical Properties
- **NEPH**: TSI 3563 integrating nephelometer - Scattering coefficients
- **Aurora**: Aurora 3000 - Scattering at RGB wavelengths

### Chemical Composition
- **OCEC**: Sunset OC/EC analyzer
- **Xact**: XRF heavy metals (Fe, Zn, Pb, Cu, Mn, etc.)
- **IGAC**: Ion chromatograph - Water-soluble ions
- **Q-ACSM**: Aerosol Chemical Speciation Monitor (registered only: the reader raises `NotImplementedError`)

### Other
- **EPA**: Taiwan EPA air quality data

> **Not readers:** `VOC` and `Minion` were removed — they are pre-aggregated,
> second-hand data (no raw log to parse). Read them with pandas and pass the
> DataFrame to the analysis functions (`voc_potentials` for VOC).

## Common Parameters

`qc=`, `output=`, `cache=`, `include=`, `instrument_options=` and `log=` take
the option objects (see *Option objects*). The older flat keywords
(`reset=`, `save_csv=`, `qc_config=`, …) still work and warn; do not write new
code with them.

| Parameter | Type | Description |
|-----------|------|-------------|
| `instrument` | str | Instrument name (see list above) |
| `path` | str/Path | Directory with raw data files |
| `start` | str/datetime | Start date (ISO format) |
| `end` | str/datetime | End date (ISO format) |
| `mean_freq` | str | Averaging frequency ('1h', '30min', '1D'); omit for native resolution (no resampling) |
| `qc` | bool/str/dict/`QC` | True=apply QC, False=parsed frame only, a path/dict=QC config, `QC(...)` to tune |
| `fill_missing` | bool | True (default)=pad to requested range; False=clamp to data coverage |
| `cache` | `Cache`/str | `'reuse'` (default); `'rebuild'`=reprocess; `Cache(mode='incremental', dir=...)`=parse only new/changed files, reuse the rest from `dir` (same result as rebuild; local scratch path, entries are pickles); `'append'`=extend the pkl cache. `Cache(workers=4)`: threads for raw-file parsing (default 1; 4 for network/synced folders; same result) |
| `output` | `Output`/path | `Output(split=)`: CSV layout `none` (default) / `month` / `year` → `{stem}_YYYY-MM.csv`; unchanged files are not rewritten |
| `include` | tuple | `'qc'`: append the numeric `QC_Code` (bit mask) and `QC_Valid` (0–1) columns to the returned frame (off by default; the output CSV always has them, for SMPS / APS the `_stats` CSV). See *QC Flags*. `'stats'`: SMPS/APS statistics columns |
| `instrument_options['size_range']` | tuple | SMPS only (accepted but ignored by APS/GRIMM): exact `(first_bin, last_bin)` nm of the window to keep, as AIM printed them, e.g. `(11.8, 593.5)`; a non-matching file is rejected. Without it, files of any AIM version are read together on the shared 64-channel/decade lattice (columns carry canonical AIM 10.3-style labels; a wider window adds columns, NaN where unmeasured); only an off-lattice grid or a window narrower than the record's is skipped, by name |
| `instrument_options['raw_freq']` | str | Override auto-detected resolution (e.g. '6min'); skips detection |
| `QC(drop_outlier_dates=)` | bool | Stray timestamps far outside the data bulk (e.g. a year-2000 row in 2023 data) are always detected and warned about. False (default)=keep them (warning tells you how to fix the source); True=drop them automatically before gridding |
| `QC(ignored_status=)` | list | Whitelist of benign statuses NOT counted as Status Error in QC (any instrument with a status check). Interpreted in that instrument's mode: string tokens for SMPS (comma-split, row passes when every token is OK/whitelisted, e.g. `['Low aerosol flow']`); numeric codes for Aurora/NEPH; integer error bits for AE33/AE43/BC1054/MA350/TEOM (TEOM status is a 32-bit bitfield); integer bit masks for APS. Entries that don't fit a mode are skipped (safe across readers) |
| `QC(config=)` | dict/Path/str | One YAML/JSON/dict for QC decisions: reader thresholds (upper-case constants, e.g. `MAX_BC`), `ignored_status_errors`, `flag_severity`, `outliers` windows; under `defaults`, `<Instrument>`, and `<Instrument>.stations.<ST>` (station = folder-name prefix). Explicit `QC(...)` fields win. Recorded in `df.attrs['qc_config']`. Thresholds/whitelist/severity need `cache='rebuild'` or `'incremental'` to take effect over a pkl cache |

## Option objects: `QC`, `Output`, `Cache`, `Log`

The decisions `RawDataReader` takes are grouped into four objects, plus
`include=` and `instrument_options=`. This is the call style going forward:

```python
from AeroViz import RawDataReader, QC, Output, Cache, Log

df = RawDataReader(
    'SMPS', '/data/XX_SMPS', start='2025-01-01', end='2025-12-31', mean_freq='1h',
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

## Inventory

`inventory(instrument, path)` lists a folder's files without parsing them
(size, mtime, matched-by-glob, date in name, and per-reader sniffs: SMPS AIM
version / layout / bin grid, AE33 backfill dumps, OCEC header-only results).
`df.attrs['summary']` has totals and variant counts. Run it before reading an
archive you did not collect.

## Data Processing

Post-processing is a flat set of **top-level functions**, grouped into four
namespaces — `chemistry`, `optical`, `size`, `voc`. Each call is self-contained:
pass a DataFrame (or a few), get a DataFrame or dict back. No processor object,
no `path_out` — call `.to_csv()` yourself if you want a file.

```python
from AeroViz import reconstruct_mass, mie, mie_lognormal, improve, merge_psd, psd_stats, voc_potentials

mass = reconstruct_mass(df_chem)              # chemistry
ext  = mie(df_pnsd, df_RI, wavelength=550)    # optical
bc   = mie_lognormal(1.95 + 0.79j, 880, geo_mean=150, geo_std=1.6,
                     total_mass=10, density=1.8)   # synthetic mode by mass (or total_number / total_volume)
imp  = improve(df_mass, df_RH, method='revised')
ofp  = voc_potentials(df_voc)                 # voc
```

> **`DataProcess(method=..., path_out=...)` is DEPRECATED** (emits
> `DeprecationWarning`, will be removed). Migrate to the top-level functions:

| Old (deprecated) | New (top-level) |
|------------------|-----------------|
| `DataProcess('Chemistry').ReConstrc_basic(df)` | `reconstruct_mass(df)` |
| `DataProcess('Optical').IMPROVE(df_mass, df_RH, method='revised')` | `improve(df_mass, df_RH, method='revised')` |
| `DataProcess('Optical').Mie(df_psd, df_m)` | `mie(df_psd, df_m)` |
| `DataProcess('SizeDistr').basic(df)` | `psd_stats(df)` |
| `DataProcess('SizeDistr').distributions(df)` | `psd_distributions(df)` |
| `DataProcess('SizeDistr').merge_SMPS_APS_v4(smps, aps, pm25)` | `merge_psd(smps, aps, df_pm25=pm25, version=4)` |
| `DataProcess('VOC').VOC_basic(df)` | `voc_potentials(df)` |

### Size distribution (`SizeDistr` replacement)

The `'SizeDistr'` method maps onto three top-level functions plus the `SizeDist`
class (the engine, NOT deprecated) for the rest:

```python
from AeroViz import psd_stats, psd_distributions, merge_psd
from AeroViz.dataProcess.SizeDistr import SizeDist

stats = psd_stats(df_pnsd)['other']        # was .basic(df)  → total_num/GMD/GSD/mode_*
dists = psd_distributions(df_pnsd)         # was .distributions(df) → number/surface/volume

# Merge SMPS + APS (every version returns {'data', 'density', ...})
merged  = merge_psd(smps, aps, version=4, df_pm25=pm25)   # v4 needs PM2.5
merged3 = merge_psd(smps, aps, version=3)                 # v3 needs no mass ref
pnsd    = merged['data']                                  # recommended merged dN/dlogDp

# Everything else goes through SizeDist directly:
psd  = SizeDist(pnsd, state='dlogdp', weighting='n')
surf = psd.to_surface(); vol = psd.to_volume()
dry  = psd.to_dry(df_gRH)                                 # was .dry_psd(...)
extd = psd.to_extinction(df_RI, method='internal')       # was .extinction_distribution(...)
modes = psd.mode_statistics()                             # per-mode stats
lung  = psd.lung_deposition(activity='light')
```

> Top-level `merge_psd` also supports `density_range=` (QC) and an EXPERIMENTAL
> `version=5` (mass-anchored density, needs `df_pm1=`, emits a warning).

## Interactive timeseries

`AeroViz.plot.timeseries_interactive(df)` gives a quick interactive (Plotly)
look at a reader result: one trace per column, click the legend to toggle
columns. Defaults to numeric, non-size-bin columns (size bins and the QC
columns excluded); `save='x.html'` exports a standalone file; `columns=[...]` picks
specific columns.

```python
from AeroViz.plot import timeseries_interactive
timeseries_interactive(df, columns=['eBC', 'AAE'])   # show=True by default
```

## Output Columns by Instrument

### AE33/AE43
- `BC1`-`BC7`: Black carbon at 7 wavelengths (ng/m³)
- `abs_370`-`abs_950`: Absorption coefficients (Mm⁻¹)
- `AAE`: Absorption Ångström Exponent (positive by convention; ~1 for black
  carbon, 2–3 when brown carbon or dust dominates)
- `eBC`: Equivalent black carbon

### SMPS/APS
The reader returns the **size distribution itself** — a `dN/dlogDp` DataFrame
whose columns are particle diameters (SMPS in nm, e.g. `11.8`, `13.6`, ...;
APS in µm). There are no statistics columns in the reader output.

Derive statistics with `psd_stats(df)` (see `AeroViz.size`):
- `psd_stats(df)['other']`: stats frame — `total_num_all`, `GMD_num_all`,
  `GSD_num_all`, `mode_num_all`, plus per-mode `*_{num,surf,vol}_{Nucleation,
  Aitken,Accumulation,Coarse}`
- `psd_stats(df)['number'|'surface'|'volume']`: dN/dS/dV-dlogDp distributions
- `merge_psd(smps, aps, ...)`: merge SMPS+APS into a continuous PSD

The main CSV of SMPS / APS is `{prefix}_dNdlogDp.csv` (the returned frame plus
the QC columns; there is no separate `{prefix}.csv`). Each read also writes a
QC-aligned `{prefix}_stats.csv` (same columns as `psd_stats(df)['other']`). `include=('stats',)` appends the
stat columns to the returned frame (by default it stays a clean PSD matrix for
the functions above). `{prefix}_dSdlogDp.csv` / `_dVdlogDp.csv` are written
only when named — `Output(files=('main', 'report', 'surface', 'volume', 'stats'))` or
`files='all'` — since they derive from number (`π·d²·dN`, `π/6·d³·dN`).
The APS raw frame keeps every diagnostic column (Event 1–4, laser power/current,
inlet pressure, total/sheath flow, pump voltages, temperatures). They are
instrument state, read at native resolution and never averaged into a product:
`RawDataReader('APS', path, qc=False)` returns that frame and
`_read_aps_raw.csv` is the same table. A `qc=False` read of SMPS / APS writes
no distribution or statistics file — those names belong to the QC'd read.
`append_diagnostics` and the `_diagnostics.csv` file of 0.6.x are gone (the
keyword warns and is ignored).

### TEOM
- `PM_NV`: Non-volatile PM (μg/m³)
- `PM_Total`: Total PM (μg/m³)
- `Volatile_Fraction`: Volatile fraction (0-1)

### Aurora/NEPH
- `sca_550`: Scattering coefficient at 550 nm (Mm⁻¹) — **primary output**
- `SAE`: Scattering Ångström Exponent (positive by convention) — **primary output**
- Aurora also keeps the per-wavelength raw channels: `B`, `G`, `R` (0° total
  scattering at blue/green/red) and `BB`, `BG`, `BR` (90° backscatter)
- NEPH keeps the same `B`, `G`, `R`, `BB`, `BG`, `BR` channels plus any
  ancillary columns (RH, pressure, temperatures, status)

Note: column names are lowercase — `sca_550` (not `Sca_550`); AE33 absorption is
`abs_550` / `abs_880` (not `Abs_550` / `Abs_880`).

### Xact
- Element symbols: `Fe`, `Zn`, `Pb`, `Cu`, `Mn`, `Cr`, `Ni`, `As`, `Cd`, etc.
- `{element}_uncert`: Uncertainty values

## QC Flags

Two columns carry QC at the intermediate stage: `QC_Flag` records **every** rule
that fired, `QC_Invalid` is the boolean **verdict**. Only `QC_Invalid` rows are
masked to NaN in the output; both columns are then dropped. So a rule can flag
something without deleting the measurement.

The output keeps the reason next to the data as two **numeric** columns, so
nothing in the product trips arithmetic. `output_<inst>.csv` always ends with
them, and `include=('qc',)` appends them to the returned frame (not included by default).

- `QC_Code` — a bit mask on one table shared by every instrument:

  | Code | Name | Meaning |
  |------|------|---------|
  | 0 | Valid | no rule fired |
  | 1 | No Data | nothing was recorded (gap, outage, padding to the requested range) — QC removed nothing |
  | 2 | Status Error | the instrument reported a fault (`Status Error`, Xact `Instrument Error`) |
  | 4 | Invalid Value | impossible / out of plausible range (`Invalid BC`, `Invalid Number Conc`, `Invalid Scat Value`, `Invalid Conc`, `Invalid Carbon`, `Invalid Value`, `Non-positive`, `Negative`, `Negative Conc`) |
  | 8 | Above Range | above the measurement range (`Above MR`, `CPC Over-range`, `Upscale Warning`) |
  | 16 | Below Detection | `Below MDL`, `High Uncertainty`, `Below Hourly Limit` |
  | 32 | Spike | `Spike`, `High Noise` |
  | 64 | Inconsistent | quantities of one row contradict each other (`Invalid AAE`, `Invalid Scat Rel`, `NV > Total`, `Hourly NV > Total`, `Ion Balance`, `Mass Closure`) |
  | 128 | Incomplete | partial record (`Missing Main`, `Missing OC`, `Truncated Scan`, `Impactor Cutoff`) |
  | 256 | Insufficient | too few readings in the hour |
  | 512 | Diagnostic | a diagnostic is off while the status is clean (`Event 4 High`, `DMA Water Ingress`, `Internal Std Drift`, `Tape Error`) |
  | 1024 | Calibration | `Calibration Mode` |
  | 2048 | Operator Outage | a window from `outlier.json`, the QC config's `outliers` or `QC(outliers=)` |

  Codes add up: `6` = Status Error + Invalid Value. Test a bit with
  `df[df.QC_Code & 2 > 0]`; `decode_qc(6)` → `'Status Error, Invalid Value'`
  (also takes a Series). The table is in `df.attrs['qc_codes']`, and each row of
  `df.attrs['qc_rules']` carries its `category` and `code`, so the exact rule
  behind a code can be looked up. Bit values are fixed for good; bits 12–15 are
  reserved.
- `QC_Valid` — the share of the row's native readings that hold a kept value
  (0–1). At native resolution it is 0 or 1.

With `mean_freq`, `QC_Code` is the OR over the period's native rows ("this
happened at some point") and `QC_Valid` says how much of the period the average
is made of — `QC_Code=2, QC_Valid=0.25` is an hour whose mean comes from 15 of
60 readings. Never average `QC_Code`; `QC_Valid` averages correctly. A code
names the *kind* of problem, not whether the values were kept (advisory rules
keep them): `QC_Valid` answers that. The size functions (`psd_stats`,
`merge_psd`, `SizeDist`, `mie`) ignore both columns; `to_netcdf` writes
`QC_Code` with CF `flag_masks`. The two columns are in the main CSV and the
file written by `aeroviz read --out`. For SMPS / APS they are in `_stats.csv`
instead: `_dNdlogDp` (the main CSV) and the optional `_dSdlogDp` / `_dVdlogDp`
stay pure diameter matrices, on the same index as `_stats.csv`. All of them are written even when QC rejects every row (empty rows, `QC_Code`
saying why), so a consumer never reads an older file in place of the result.

Each rule has a severity: `error` (default, masks the row) or `warning`
(advisory — recorded and logged, data kept). Advisory by default:
`Insufficient` (every reader that has it), OCEC `Below MDL`, Xact
`Upscale Warning` and `High Uncertainty`. Reclassify per run:

```python
from AeroViz import RawDataReader, QC

# tighten an advisory flag back into an invalidating one
RawDataReader('SMPS', path, qc=QC(severity={'Insufficient': 'error'}))

# demote one — the closest thing to switching a check off (rule still runs and
# still shows in QC_Flag, but the row keeps its values)
RawDataReader('AE33', path, qc=QC(severity={'Invalid AAE': 'warning'}))
```

Any flag can be named, including `Invalid AAE` (raised late, once AAE exists). A
key naming no rule of that instrument raises `ValueError` — typos are not
silently ignored. Only `qc=False` stops rules running altogether.

Flag values:
- `Valid`: Data passed all QC checks
- `Insufficient`: An hour is thinly covered — **advisory**, so the data is kept (it is about whether an *average* over that hour is representative, not whether the readings are real)
- `Status Error`: Instrument status error
- `Invalid BC` / `Invalid Number Conc`: Out of range values
- `Spike`: Detected sudden value changes
- `Above MR`: Above the instrument's stated measurement range (IGAC)
- `Negative Conc`: Negative concentration in a size channel (GRIMM)
- `Event 4 High`: APS Event 4 (time of flight out of range) > 100 in the scan (`MAX_EVENT4`); the > 5 µm bins are fake while status flags stay clean

For Xact / IGAC the detection limits are reported as a **per-column diagnostic**
in the log (`log_below_mdl`) rather than a row-level flag — with 17–45 species,
per-column counts say more than one flag. MDL/MR values come from
`config/supported_instruments.py` (`reader.MDL` / `reader.MR`). OCEC does flag
`Below MDL`, at `warning` severity, so its data is kept too.

SMPS-specific: `Status Error` is OR'd across both `Status Flag` and
`Instrument Errors`. `'None'` / `'nan'` / `''` and the positive `'Normal
Scan'` sentinel are all treated as "no error reported" in either column
(the `Instrument Errors` column is empty-when-OK on some instruments but
carries `'Normal Scan'` on others — both pass). Whitelist known-benign
tokens with `qc=QC(ignored_status=['Low aerosol flow', ...])`.

`QC(ignored_status=)` is **not SMPS-only** — every instrument with a
status check honors it, interpreted in that instrument's mode (string
tokens / numeric codes / error bits / bit masks); see the parameter table.

### NetCDF export and the command line

`to_netcdf(df, 'x.nc')` writes a reader result CF-style — `df.attrs` as global
attributes, size distributions as a `(time, diameter)` variable — and
`read_netcdf` reverses it (`pip install AeroViz[netcdf]`). The `aeroviz`
command wraps the API: `aeroviz read SMPS /data/XX_SMPS --start … --freq 1h
--out x.nc --report x.md`, `aeroviz inventory SMPS /data/XX_SMPS`,
`aeroviz instruments`.

### QC configuration file and report

`qc='qc.yaml'` loads thresholds, whitelist, severities and outlier
windows per instrument and per station (`AE33: {thresholds: {MAX_BC: 15000},
stations: {XX: {thresholds: {MAX_BC: 9000}}}}`); precedence `defaults` <
instrument < station < explicit `QC(...)` fields. `write_qc_report(df, 'report.md')`
renders provenance, rates, the `qc_rules` table, status conditions, monthly
availability and the applied config from `df.attrs` as Markdown.

## Reader Metadata (`df.attrs`)

Every `RawDataReader` result carries metadata in `df.attrs`. With the default
`fill_missing=True` the output is padded to the *requested* range, so the frame
can be mostly NaN — use `df.attrs['coverage_*']` to learn what the files
**actually** contained without scanning for non-null rows (or pass
`fill_missing=False` to clamp the grid to that coverage).

```python
df = RawDataReader('AE33', '/data/XX_AE33', start='2024-01-01', end='2024-12-31')

df.attrs['coverage_start']   # Timestamp — first row with real data
df.attrs['coverage_end']     # Timestamp — last row with real data (None if no data in range)
df.attrs['requested_start']  # what you asked for
df.attrs['n_files']          # how many raw files were read
df.attrs['total_rate']       # overall % valid (QC path only)
```

| Key | When | Meaning |
|-----|------|---------|
| `instrument`, `station`, `source_path`, `n_files` | always | provenance |
| `coverage_start` / `coverage_end` | always | real data span (ignores NaN padding) |
| `requested_start` / `requested_end` | always | the range you passed |
| `raw_freq` | always | native frequency, auto-detected per file (config is fallback) |
| `freq_mixed` | always | True if files had differing resolutions (most-common was used) |
| `freq_schedule` | always | `[[start, freq], ...]` when each resolution period is kept on its own grid (SMPS: scan period changed on purpose); `None` for one grid |
| `fill_missing` | always | whether the grid was padded to the request or clamped to coverage |
| `aeroviz_version`, `processed_at` | always | build / run stamp |
| `mean_freq`, `qc_applied`, `qc_freq` | qc on | output frequency + QC mode |
| `acquisition_rate`, `yield_rate`, `total_rate` | qc on | overall rates (%) |
| `qc_rules` / `qc_recent` | qc on | per-rule counts over the whole read / over the last `RECENT_QC_HOURS` (3) h ending at the last recorded row (`{hours, start, end, rows, rules}`, same row shape) — use `qc_recent` to say why the *latest* data is empty |

`attrs` survive `to_pickle`/`read_pickle` and `resample` (pandas >= 2), but are
dropped by `concat` of frames with conflicting attrs — re-stamp if you merge.

**Caching:** with `cache='reuse'` (default) the parsed result is cached as a pkl
under `{instrument}_outputs/`. The cache stores the *canonical* frame — data on
its native grid over the files' own coverage, **not** padded to any range — so
a cache hit still applies the current call's `start`/`end` and `fill_missing`
and re-stamps `df.attrs`. Pre-existing pkls from older versions are detected as
stale and re-parsed automatically.

**Incremental reads:** pass `cache=Cache(mode='incremental', dir=...)` to parse only
files that are new or changed since the last run (one pickle per raw file under
`dir`, keyed by name/size/mtime/version); the merged frame, QC and
resampling still run in full, so the result equals `cache='rebuild'`.
`df.attrs['parse_cache_hits']` / `['parse_cache_parsed']` say how much was reused.

**Frequency detection:** each file's resolution is auto-detected (regular
`inferred_freq`, else median timestamp delta); `meta['freq']` in the instrument
config is only a last-resort fallback. If files in one batch disagree, the
most-common resolution is used and `freq_mixed` is set with a warning — pass
`instrument_options={'raw_freq': ...}` to force one. SMPS instead keeps each period on its own grid
(`df.attrs['freq_schedule']`), so a 6-minute record that moves to 5-minute
scans loses nothing; the index is then regular within a period, not overall. Off-grid timestamps (e.g. 08:20 on an hourly grid) are
snapped by rounding each row to its nearest grid bin, so a single reading is
never duplicated across two slots.

## Example Workflows

### Black Carbon Analysis
```python
from AeroViz import RawDataReader

# Read AE33 data
bc_data = RawDataReader(
    instrument='AE33',
    path='/data/AE33',
    start='2024-01-01',
    end='2024-06-30'
)

# Key columns: BC1-BC7, abs_370-abs_950, AAE, eBC
print(bc_data[['eBC', 'AAE']].describe())
```

### Size Distribution Analysis
```python
from AeroViz import RawDataReader, psd_stats

# Read SMPS data, pinning the size grid — returns dN/dlogDp (diameters as columns)
smps = RawDataReader(
    instrument='SMPS',
    path='/data/SMPS',
    start='2024-01-01',
    end='2024-06-30',
    instrument_options={'size_range': (11.8, 593.5)}  # nm, the grid's exact first and last bin
)

# Derive statistics from the distribution
stats = psd_stats(smps)['other']
print(stats['total_num_all'].mean())   # total number concentration (#/cm³)
```

### Heavy Metal Analysis
```python
# Read Xact XRF data
xrf = RawDataReader(
    instrument='Xact',
    path='/data/Xact',
    start='2024-01-01',
    end='2024-06-30'
)

# Common elements: Fe, Zn, Pb, Cu, Mn, Cr, Ni
print(xrf[['Fe', 'Zn', 'Pb']].describe())
```

## File Structure

```
/data/
├── XX_AE33/           # Station_Instrument format
│   ├── *.dat          # Raw data files
│   └── ae33_outputs/  # Processed outputs
│       ├── output_ae33.csv
│       ├── _read_ae33_qc.csv
│       └── report.json
├── XX_SMPS/
├── XX_TEOM/
└── ...
```

## Tips for AI

1. `start` / `end` are optional — omit to read the files' full coverage (one
   side may be given to bound just that end); `df.attrs['coverage_*']` reports
   what was actually found
2. Use `qc=True` for quality-controlled data
3. Use `cache='rebuild'` only when reprocessing is needed
4. Read with `include=('qc',)` (or open the output CSV; SMPS / APS: the `_stats` CSV) to see per row why data is missing: `QC_Code` 1 = no data, any other bit = the kind of QC rule that fired; `decode_qc` spells a code out
5. SMPS takes `instrument_options={'size_range': (lo, hi)}`: an exact-match guard on the bin grid, not a filter (slice the columns to narrow the range)
