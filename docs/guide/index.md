# Getting Started

Install, try one example on the bundled data, then read your own instrument files.

## Installation

```bash
pip install "AeroViz[plot]"      # drop [plot] if you only read and process data
```

Python 3.10+; wheels for Linux, macOS and Windows. Extras, building from
source and common install problems: [Installation](../installation.md).

### Try it without any data

The package ships two months of hourly data, so this runs as it is:

```python
from AeroViz import DataBase, plot

df = DataBase(load_data=True)          # a pandas DataFrame, 2021-02 to 2021-03
plot.timeseries(df, y='PM2.5')
plot.scatter(df, x='PM2.5', y='Extinction')
```

The steps below do the same with your own instrument files.

---

## Quick Start

### 0. Prepare the folder

- **One instrument per folder.** Put that instrument's raw files in it as the
  instrument wrote them (no renaming, no merging).
- **Name it `<STATION>_<INSTRUMENT>`**, e.g. `XX_AE33`. The first two
  characters are taken as the station code; it is recorded in
  `df.attrs['station']` and used for per-station QC settings.
- **Outputs go next to the data**, in `<instrument>_outputs/` inside the same
  folder (CSV, log, QC report and a parse cache), so the folder must be writable.

```
/data/XX_AE33/
├── AE33_AE33-S05-00503_20250305.dat
├── ...
└── ae33_outputs/          ← created on the first read
```

### 1. Read the data

```python
from AeroViz import RawDataReader

df = RawDataReader(
    'AE33', '/data/XX_AE33',
    start='2025-03-05', end='2025-03-05 23:59',   # always as keywords
    mean_freq='1h',                               # omit for native 1-min data
)

print(df[['eBC', 'AAE', 'abs_550', 'abs_880']].head().round(2))
print(df.attrs['total_rate'])
```

Output (one day of the AE33 test file shipped with the repository):

```
                        eBC   AAE  abs_550  abs_880
time
2025-03-05 00:00:00  136.73  1.25     1.85     1.06
2025-03-05 01:00:00  114.64  1.15     1.48     0.89
2025-03-05 02:00:00  115.79  1.14     1.58     0.90
2025-03-05 03:00:00   73.38  1.12     0.99     0.57
2025-03-05 04:00:00   82.51  1.20     1.12     0.64
91.7
```

The reader also prints a summary: how many rows each QC rule removed, the
coverage, and where the outputs were written. The full column list is
`BC1`–`BC7`, `abs_370`–`abs_950`, `abs_550`, `AAE`, `eBC` plus the AE33's
own diagnostics (`Delta-C`, `K1`–`K7`, `BB(%)`); each instrument page lists its
outputs, e.g. [AE33](../api/instruments/aethalometers/AE33.md).

!!! tip "Five words you will meet"
    - **QC** — the reader's quality checks; rows that fail are set to NaN.
    - **`QC_Flag`** — which rules fired on a row (kept in `_read_*_qc.csv`).
    - **advisory** — a flag that is recorded but does *not* remove the row.
    - **`total_rate`** — % of the requested hours that have valid data.
    - **L0–L3** — raw file → parsed → QC-flagged → averaged output; see [Data Levels](data-levels.md).

### 2. Process

```python
from AeroViz import psd_stats, reconstruct_mass

stats = psd_stats(smps)['other']     # smps = RawDataReader('SMPS', ...)
mass = reconstruct_mass(df_chem)     # 7 ion/OC/EC/Fe columns, see the chemistry page
```

Each analysis tutorial shows how to build its input from reader output:
[size distribution](size_distribution.md), [chemistry](chemical_analysis.md),
[optical closure](optical_closure.md), [VOC](voc_analysis.md).

### 3. Plot

```python
from AeroViz import plot, DataBase

# Your AE33 frame from step 1: plot its equivalent black carbon
plot.timeseries(df, y='eBC')

# Or the bundled demo dataset, which has several instruments side by side
demo = DataBase(load_data=True)
plot.scatter(demo, x='BC', y='PM2.5')
```

---

## Core Concepts

### RawDataReader

A unified data reading interface supporting multiple aerosol instruments:

| Category | Instruments |
|----------|-------------|
| Black Carbon | AE33, AE43, BC1054, MA350 |
| Scattering | NEPH, Aurora |
| Size Distribution | SMPS, APS, GRIMM |
| Chemical | IGAC, OCEC, Xact |
| Mass | TEOM, BAM1020 |
| External / reference | EPA (Taiwan EPA hourly export) |

`Q-ACSM` is registered but its reader is not implemented yet. `VOC` and
`Minion` are **not** readable through `RawDataReader` (removed in v0.4.0):
read them with pandas and go straight to the analysis functions.

See [RawDataReader Usage](rawdatareader.md)

### Post-Processing Functions

Top-level functions organized into four namespaces:

| Namespace | Function |
|-----------|----------|
| `size` | Size distribution processing, merging, conversion |
| `chemistry` | Mass reconstruction, ion balance, kappa calculation |
| `optical` | Mie calculation, IMPROVE, RI retrieval |
| `voc` | OFP, SOAP calculation |

See [Post-Processing Functions Tutorial](dataprocess.md)

### Plot

The visualization module provides various chart types:

- Basic charts: scatter, bar, box, violin, pie
- Time analysis: timeseries, timeseries_interactive, diurnal_pattern
- Advanced charts: contour, corr_matrix, meteorology.wind_rose, meteorology.CBPF

See [Visualization Tutorial](visualization.md)

---

## Examples

| Example | Description |
|---------|-------------|
| [RawDataReader Usage](rawdatareader.md) | Reading each instrument, date range, resampling, QC report, output files |
| [Size Distribution Analysis](size_distribution.md) | SMPS-APS merging, distribution conversion, statistical calculation |
| [Optical Closure Analysis](optical_closure.md) | Mie calculation, IMPROVE, refractive index retrieval |
| [Chemical Composition Analysis](chemical_analysis.md) | Mass reconstruction, ion balance, kappa calculation |
| [VOC Analysis](voc_analysis.md) | OFP, SOAP calculation |

---

## Next Steps

- Read the [Theoretical Background](../theory/index.md) to understand calculation principles
- Refer to the [API Documentation](../api/index.md) for detailed parameters
