<div align="center">

# AeroViz

**Aerosol Data Processing and Visualization Toolkit for Atmospheric Research**

[![Python](https://img.shields.io/pypi/pyversions/aeroviz?logo=python)](https://pypi.org/project/aeroviz/)
[![PyPI](https://img.shields.io/pypi/v/aeroviz?logo=pypi)](https://pypi.org/project/aeroviz/)
[![Pytest](https://img.shields.io/github/actions/workflow/status/Alex870521/aeroviz/pytest.yml?logo=pytest&label=pytest)](https://github.com/Alex870521/AeroViz/actions)
[![Documentation](https://img.shields.io/badge/docs-MkDocs-blue?logo=materialformkdocs)](https://alex870521.github.io/AeroViz/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

</div>

AeroViz is a Python toolkit for reading, processing, and visualizing aerosol measurement data. It reads 15 atmospheric instruments with built-in quality control, data processing, and publication-ready visualizations.

## Installation

```bash
pip install AeroViz
```

Pure Python — one wheel for every platform, no compiler needed.
Plotting lives in an extra: `pip install "AeroViz[plot]"`. Details, building from
source and troubleshooting: [Installation](https://alex870521.github.io/AeroViz/installation/).

## Quick Start

No data at hand? The package ships two months of hourly demo data
(`pip install "AeroViz[plot]"` for the figures):

```python
from AeroViz import load_demo, plot

df = load_demo()   # a pandas DataFrame, 2021-02 to 2021-03
plot.timeseries(df, y='PM2.5')
plot.scatter(df, x='PM2.5', y='Extinction')
```

With your own instrument files, one instrument per folder:

```python
from AeroViz import RawDataReader

df = RawDataReader(
    'AE33', '/path/to/data',
    start='2024-01-01',  # optional — omit to read the files' full coverage
    end='2024-12-31',    # optional
    mean_freq='1h',      # optional — '1h' resamples to hourly; omit for native resolution
)
print(df[['eBC', 'AAE']].describe())

# Or read everything the files contain, at native resolution:
df_all = RawDataReader('AE33', '/path/to/data')
print(df_all.attrs['coverage_start'], '→', df_all.attrs['coverage_end'])
```

> [!IMPORTANT]
> **Upgrading to 0.7.0:** the reader options are grouped into `QC`, `Output`,
> `Cache` and `Log` objects (the old keywords still work, with a warning);
> SMPS / APS write fewer files by default; plot functions no longer call
> `plt.show()`; `isoropia()` is gone. See the
> [changelog](docs/CHANGELOG.md) and the
> [RawDataReader guide](https://alex870521.github.io/AeroViz/guide/rawdatareader/).

## Supported Instruments

| Category | Instruments |
|----------|-------------|
| Black carbon / absorption | AE33, AE43, BC1054, MA350 |
| Particle sizers | SMPS, APS, GRIMM |
| Mass concentration | TEOM, BAM1020 |
| Optical | NEPH, Aurora |
| Chemical composition | Xact, OCEC, IGAC |

See the [instrument reference](https://alex870521.github.io/AeroViz/api/instruments/)
for output columns and per-instrument notes.

## Usage

`RawDataReader` returns a pandas `DataFrame`. Key options (`QC`, `Output` and
`Cache` come from `from AeroViz import QC, Output, Cache`):

- `start` / `end` — optional date range (omit for the files' full coverage)
- `mean_freq` — resample frequency, e.g. `'1h'` (omit for native resolution)
- `qc` — quality control, on by default: rows that fail a rule are blanked and
  the rates are reported. `qc=QC(config='qc.yaml')` changes the thresholds
- `include=('qc',)` — add `QC_Code` / `QC_Valid` to the result, saying per row why it is empty
- `output=Output(dir=..., files=...)` — where the CSV products go and which ones
- `cache=Cache(mode='incremental')` — re-read only the files that changed
- `fill_missing` — pad to the requested range (default) or clamp to coverage

Result metadata — coverage, QC rates, native frequency and more — is attached to
`df.attrs`. The [RawDataReader guide](https://alex870521.github.io/AeroViz/guide/rawdatareader/)
has the full parameter list, QC flags, and `df.attrs` reference.

## Data Processing & Visualization

```python
from AeroViz import reconstruct_mass, improve, mie, merge_psd, voc_potentials, plot
from AeroViz.plot import timeseries_interactive
```

- **Top-level processing functions** — each takes a DataFrame (or a few) and
  returns a DataFrame/dict: `reconstruct_mass` & `volume_ri`/`kappa` (chemistry),
  `improve`/`mie`/`retrieve_ri` (optical), `merge_psd`/`psd_stats` (size
  distribution), `voc_potentials` (OFP, SOAP). They are grouped under the
  `chemistry`, `optical`, `size`, `voc` namespaces too.
- **`plot`** — publication-ready matplotlib figures (`timeseries`,
  `diurnal_pattern`, `scatter`, `meteorology.wind_rose`, …).
- **`timeseries_interactive(df)`** — quick interactive Plotly viewer; click the
  legend to toggle columns, or `save='out.html'` for a standalone file.

> **`DataProcess(...)` is deprecated** (it still works but emits a
> `DeprecationWarning`); use the top-level functions above.

See the [user guide](https://alex870521.github.io/AeroViz/) for details.

## Documentation

- [Full Documentation](https://alex870521.github.io/AeroViz/)
- [Installation](https://alex870521.github.io/AeroViz/installation/) · [Getting Started](https://alex870521.github.io/AeroViz/guide/) · [RawDataReader Usage](https://alex870521.github.io/AeroViz/guide/rawdatareader/)
- [Supported Instruments](https://alex870521.github.io/AeroViz/api/instruments/) · [Gallery](https://alex870521.github.io/AeroViz/gallery/)
- [Changelog](docs/CHANGELOG.md)

## Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for the
development setup and release workflow, and
[GitHub Issues](https://github.com/Alex870521/AeroViz/issues) for bug reports
and feature requests.

## License

MIT License - see [LICENSE](LICENSE) for details.

## Citation

If you use AeroViz in your research, please cite it. The metadata is in
[CITATION.cff](CITATION.cff); GitHub's "Cite this repository" button gives APA and BibTeX.


<div align="center">

## Contributors

<a href="https://github.com/Alex870521"><img src="https://github.com/Alex870521.png" width="40" height="40" alt="Alex870521" style="border-radius: 50%;"></a>
<a href="https://github.com/yrr-Su"><img src="https://github.com/yrr-Su.png" width="40" height="40" alt="yrr-Su" style="border-radius: 50%;"></a>
<a href="https://github.com/Masbear"><img src="https://github.com/Masbear.png" width="40" height="40" alt="Masbear" style="border-radius: 50%;"></a>

</div>
