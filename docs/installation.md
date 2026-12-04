# Installation

```bash
pip install AeroViz
```

AeroViz is pure Python (since 0.7.0): one wheel installs on Linux, macOS and
Windows, Python 3.10 through 3.14, with no compiler needed.

!!! note "ISORROPIA II moved out in 0.7.0"
    The bundled Fortran ISORROPIA II solver behind `isoropia()` was removed.
    How to keep using it: [ISORROPIA II](guide/isorropia.md).

## What the base install contains

The base package is deliberately small: only what reading data and the size /
optical / chemistry maths need.

| Dependency | Why |
|---|---|
| pandas ≥ 2.2.2, numpy ≥ 2.0 | frames and arrays |
| scipy ≥ 1.15 | Mie and size-distribution maths |
| numba ≥ 0.61.2 | the QC and pre-processing hot loops (`@jit(nopython=True)` only) |
| rich ~ 13.9, tabulate | reader console output and tables |

`import AeroViz`, `RawDataReader` and every post-processing function work with
just this.

## Plotting: the `plot` extra

Everything under `AeroViz.plot` — matplotlib, seaborn, scikit-learn, windrose,
cartopy, plotly — lives in an optional extra, because those packages account
for most of the install size (plotly alone is ~88 MB; cartopy pulls in pyproj
and shapely).

```bash
pip install "AeroViz[plot]"
```

Without it the package still imports; the first call into `AeroViz.plot`
raises an `ImportError` telling you to install the extra.

## All optional extras

| Extra | Adds | Needed for |
|---|---|---|
| `plot` | matplotlib, seaborn, scikit-learn, windrose, cartopy, plotly | everything under `AeroViz.plot` |
| `netcdf` | xarray, netCDF4 | `to_netcdf` / `read_netcdf`, `aeroviz read … --out x.nc` |
| `test` | pytest (+ cov, mock), pyarrow, and the two extras above | running the test suite |
| `dev` | black, isort, flake8, mypy, build, twine, commitizen, tox | linting and releasing |
| `docs` | mkdocs, mkdocs-material, mkdocstrings, git-revision-date plugin | building this site |

Combine them with commas: `pip install "AeroViz[plot,netcdf]"`.

## Building from source

No toolchain needed — an editable install is a plain pip install:

```bash
git clone https://github.com/Alex870521/AeroViz.git
cd AeroViz
pip install -e ".[plot]"          # add ,test,dev for the test suite and linters
```

## Check it works

```python
from importlib.metadata import version
print(version('AeroViz'))

from AeroViz import RawDataReader, psd_stats, reconstruct_mass   # base install
from AeroViz import plot                                          # needs the plot extra
```

## Common problems

- **`ImportError` mentioning matplotlib / plotly / cartopy** — you called into
  `AeroViz.plot` without the extra. `pip install "AeroViz[plot]"`.
- **`NotImplementedError` from `isoropia()`** — it was removed in 0.7.0; see
  [ISORROPIA II](guide/isorropia.md).
- **numba refuses to install next to another package** — AeroViz only needs
  numba ≥ 0.61.2, and is tested at that floor, so pin numba to what the other
  package wants as long as it is ≥ 0.61.2.

Next: [Getting Started](guide/index.md) for a first read, or
[RawDataReader Usage](guide/rawdatareader.md) for every parameter.
