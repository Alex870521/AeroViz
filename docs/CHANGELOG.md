## v0.7.2 (2026-12-31)

### Fix

- **readers**: the row kept among rows with the same timestamp no longer depends on file order
- **xact**: build each hour from every sample that started in it, weighted by volume
- **xact**: invalidate hours with less than 30 minutes sampled (`Short Sampling`)
- **ocec**: keep the longest sample when several round to the same hour
- **ocec**, **bam1020**: flag only isolated points as spikes
- **teom**: reject rows where PM_NV and PM_Total are both zero (`No Output`)
- **teom**: reject the shelf held between two spikes (`Held Step`)

The parsed-file cache format changed, so cached parses are rebuilt on first read.

## v0.7.1 (2026-12-24)

### Feat

- **smps**: blank bins above an impactor D50 and flag Impactor Cutoff
- **reader**: report.json records the AeroViz version that wrote it
- **reader**: df.attrs['qc_recent'] — which rules fired in the last hours

### Fix

- **teom**: judge the sign near the detection limit per hour, not per row
- **igac**: judge Ion Balance on the equivalent ratio, not the mass ratio
- **reader**: an hour with exactly 50 % valid points counts toward the rates

## v0.7.0 (2026-12-06)

### BREAKING CHANGE

- `{prefix}_dSdlogDp.csv` and `{prefix}_dVdlogDp.csv` are
no longer written unless asked for. Pass
`Output(files=('main', 'surface', 'volume', 'stats'))` or `files='all'`
(the old `size_dist_outputs=(..., 'surface', 'volume')` still works).
- SMPS / APS no longer write output_{inst}.csv, and the
_read_*_raw.csv / _read_*_qc.csv files are written only when asked for.
- no plot function calls plt.show() any more (pass show=True)
and the caller's rcParams are left alone.
- isoropia() no longer computes anything and raises
NotImplementedError. Use AeroViz<0.7 or a standalone ISORROPIA II.

### Feat

- **reader**: SMPS / APS keep QC_Code and QC_Valid in the stats file only
- **fetch**: keep data responses on disk for a week
- **tools**: load_demo, load_demo_psd and group_stats replace DataBase and DataClassifier
- **reader**: surface / volume distribution files off by default
- **reader**: one number-distribution file; intermediate CSVs off by default
- **reader**: group quiet and log_level into log=Log(console, level)
- **reader**: cap the log file at 5 MB
- **reader**: group RawDataReader options into QC, Output and Cache
- **reader**: report next to the data why a row is empty
- **optical**: black-carbon source apportionment; retrieve_ri scales residuals from the data
- **plot**: plot functions no longer touch global state or show; new plots
- **ae33**: decode the status register by field and flag tape errors

### Fix

- **optical**: retrieve_ri followed rounding noise when nothing absorbs
- **plot**: any figure with RH on an axis failed to draw
- **reader**: four faults found while documenting the QC flows
- **reader**: expand `~` in the data, output, cache and QC config paths
- **reader**: name the option objects in the hints the reader prints
- **reader**: three cases where the output files or the QC summary were wrong
- **fetch**: stop PyCharm treating a catalog dataset as a table
- type-check every module, and the bugs that turned up
- make the untested analysis functions work; faster merge, honest CBPF, lint in CI
- **plot**: make timeseries, contour, diurnal_pattern and wind_rose run on real frames
- **chemistry**: select reconstruct_mass inputs by column name

### Refactor

- **tools**: remove the unused data_table helper
- split _read_raw_files into six steps; annotate 96 return types
- **reader**: split AbstractReader into a core and three mixins
- **chemistry**: remove the bundled ISORROPIA II Fortran solver

### Perf

- **merge**: The inner loop of the v3/v4 shift search ran once per timestamp for each
shift candidate as pandas Series, and most of its time went to index
alignment. Same arithmetic on plain arrays: output is bit-identical, and
v4 on 24 rows drops from 19 s to 7 s under the profiler.

## v0.6.1 (2026-12-04)

### Feat

- **aps**: flag scans with Event 4 above 100 as invalid

## v0.6.0 (2026-12-03)

### BREAKING CHANGE

- Client.stations(), variables() and timeseries() from 0.5.3 are
removed; use client.dataset('timeseries').stations() / .variables(station,
instrument) and client.get('timeseries', station=..., instrument=...,
variables=..., start=..., end=...). The unreleased psd() and source() are gone too.

### Feat

- **fetch**: a generic client driven by the server's dataset catalog
- **aps**: keep Event 1–4, laser, flow and pressure diagnostics

## v0.5.3 (2026-12-02)

### Feat

- **fetch**: client for the lab data API (AeroViz.fetch)

### Fix

- **smps**: rate the CPC per scan; add the 3789 and identify counters by serial

## v0.5.2 (2026-11-20)

### Feat

- **smps**: identify size bins by lattice channel; keep each scan period on its own grid

## v0.5.1 (2026-10-18)

### Feat

- **reader**: one grouped terminal summary per read, with clickable output paths
- **reader**: read the older Xact per-sample *_output.txt export
- **reader**: convert dN / dS / dV / dM exports to dN/dlogDp; record and check the unit in attrs
- to_netcdf / read_netcdf (CF-style export) and the `aeroviz` command line
- **optical**: lognormal modes by mass/volume, hatch_choate, mie_contribution plot; fix ln(10) in lognormal builder
- **reader**: qc_config document + write_qc_report
- **reader**: inventory() — describe a raw folder without parsing it
- **reader**: output_split — CSV products per month/year, written only when changed
- **reader**: parse_workers — thread the raw-file parse, merge in file order

### Fix

- **qc**: numeric status columns compared as text no longer flag every scan
- **reader**: one SMPS metadata schema across AIM versions; CPC over-range on AIM 10.3/11.x
- **reader**: skip SMPS/APS exports that are not dN/dlogDp

### Perf

- **size**: vectorise to_surface / to_volume and build the statistics frame once

## v0.5.0 (2026-10-03)

### Feat

- **reader**: size_dist_outputs — choose which SMPS/APS sidecars are written
- **reader**: per-file parse cache — reset='incremental' parses only new or changed files
- **reader**: save_csv switch for the {prefix}.csv output

### Fix

- **ae33**: skip station-side backfill dumps
- **ocec**: skip header-only LCRes results files

### Perf

- **smps**: read each export once

## v0.4.8 (2026-09-14)

### Feat

- **smps**: `Truncated Scan` QC rule -- counts only in the smallest bins, nothing above

### Fix

- **optical**: Mie kernels use scipy trapezoid -- numpy 2.4 removed np.trapz
- **qc**: text-mode status check no longer dies on blank statuses under pandas 3

## v0.4.7 (2026-09-11)

### Fix

- **plot**: remove stray breakpoint() from corr_matrix

## v0.4.6 (2026-09-09)

### Feat

- **SMPS**: reject scans where a bin exceeds what the CPC can count

### Fix

- **readers**: total concentration used a natural log, inflating it 2.3x

## v0.4.5 (2026-08-28)

### Fix

- **MA350**: divide the published cross section by C, so abs is absorption

## v0.4.4 (2026-08-25)

### Feat

- **reader**: decode the status register into named conditions
- **reader**: record the per-rule QC verdict in df.attrs

### Refactor

- **readers**: one status-decode contract for every instrument

## v0.4.3 (2026-08-23)

### Feat

- **AE33**: add Delta-C and pass K1–K7 through the reader output
- **deps**: move plotting stack behind a [plot] extra, 12 core deps down to 6

### Fix

- **deps**: lower the numba floor to 0.61.2 so AeroViz can coexist with esat

## v0.4.2 (2026-08-11)

### Fix

- **TEOM**: parse English month names in remote-format timestamps
- **qc**: let flag_severity reach late flags, and reject names it cannot match

## v0.4.1 (2026-07-30)

### Fix

- **optical**: report AAE/SAE positive and stop inverting the extrapolation
- **deps**: correct the pandas floor, and test every floor instead of one

## v0.4.0 (2026-07-27)

### BREAKING CHANGE

- `_read_*_qc.pkl` / `.csv` gain a `QC_Invalid` column and
existing caches are invalidated (CACHE_FORMAT 3), so the next read re-parses
from raw. Rows flagged only `Below MDL` (OCEC) or `Upscale Warning` (Xact)
now keep their values instead of being NaN, which also raises those
instruments' yield rates. Pass flag_severity={...} to restore the old
strictness.
- RawDataReader('VOC', ...) and RawDataReader('Minion', ...)
now raise KeyError. Read those files with pandas and pass the DataFrame to
the analysis functions (VOC -> voc_potentials).

### Feat

- **xact**: classify elements by measurement uncertainty, from the manual
- **qc**: split QC flags into invalidating vs advisory severity
- **reader**: give GRIMM QC, register Q-ACSM as pending, wire Xact/IGAC MDL
- remove VOC and Minion from RawDataReader

### Fix

- **deps**: make the [docs] extra able to build the docs
- **tests**: make the OCEC text-column check pandas-3 proof, and test the floor
- **qc**: stop Insufficient deleting the head and tail of every read
- **reader**: keep the metadata L1 was discarding; record BC1054's two clocks
- **time-grid**: keep the native grid at the instrument's real period
- **reader**: correct completeness freq, honour mean_freq, find every status column

## v0.3.4 (2026-05-29)

### Feat

- **qc**: generalize ignored_status_errors whitelist to all status modes

### Fix

- **teom**: treat status as 32-bit bitfield (numeric -> bitwise)
- **smps**: treat 'Normal Scan' as OK in Instrument Errors column

### Refactor

- **voc**: single source of truth for species; thin the reader

## v0.3.3 (2026-05-29)

### Fix

- **aps**: loud date-format + transpose fallbacks; bin-grid drift tripwire
- **readers**: document and log firmware drift in OCEC and TEOM
- **smps**: isolate mixed AIM 10.3/11.x folders and add status whitelist

## v0.3.2 (2026-05-25)

### Feat

- **merge**: add EXPERIMENTAL v5 mass-anchored merge (測試中)
- **reader**: SMPS/APS return dN/dlogDp; stats via psd_stats + sidecar
- **reader**: warn on stray out-of-range timestamps before gridding

### Fix

- **optical**: improve() accepts single-column df_RH
- **plot**: box categorical/float-bin support; escape % in Unit; silence noise
- **plot**: use per-column mean in violin scatter
- **examples**: correct stale API usage across examples

### Refactor

- **merge**: share v3/v4 _powerlaw_fit_dN via _core
- **merge**: share v1/v2 overlap_fitting + shift_data_process via _core
- **merge**: consolidate _merge_data into shared _core.merge_data
- **merge**: unify SMPS-APS output, add density_range QC, dedup core

## v0.3.1 (2026-05-23)

### Feat

- **plot**: add interactive timeseries viewer (Plotly)
- **reader**: make resampling opt-in via mean_freq
- **reader**: make start and end optional
- **reader**: time-grid overhaul, df.attrs metadata, and canonical cache

### Fix

- **reader**: repair Minion's broken time_aware_IQR_QC call

### Refactor

- **reader**: use shared QualityControl.iqr for IGAC ion balance

## v0.3.0 (2026-05-21)

### BREAKING CHANGE

- Build backend switched from setuptools to **meson-python**. Contributors
  building from source now need `gfortran` in addition to Python deps
  (Linux: `apt install gfortran`; macOS: `brew install gcc`; Windows:
  rtools45). End-user `pip install AeroViz` is unchanged — pip auto-picks
  the prebuilt wheel for the user's platform.
- The bundled `isrpia2.exe` (1.5 MB, 32-bit Windows only) has been
  removed. `isoropia()` now calls the ISORROPIA II Fortran library
  natively via an f2py extension; works on macOS (arm64 + x86_64),
  Linux x86_64, and Windows AMD64. The `path_out` parameter is retained
  but no longer used.
- `setup.py` and `scripts/install_*.{sh,bat}` removed (obsolete with
  meson-python; `pip install AeroViz` covers all use cases).

### Feat

- **chemistry**: cross-platform ISORROPIA II via native f2py extension.
  Same Fortran numerics as the legacy `isrpia2.exe` (sourced from
  GEOS-Chem 14.3.1, original copyright Nenes/Fountoukis/Capps preserved
  in `THIRD_PARTY_NOTICES.md`). ~25x faster on bulk batches (100k rows
  in ~0.38 s).
- **optical**: PyMieScatt-parity additions — angular scattering
  (`scattering_function`, `scattering_function_sd`, `phase_matrix`,
  `nephelometer_truncation_correction`), Aden-Kerker coated-sphere Mie
  (`mie_core_shell`, `mie_core_shell_sd`), iterative RI retrieval
  (`iterative_inversion`, `iterative_inversion_sd`,
  `contour_intersection`).
- Top-level flat-import API across every sub-namespace:
  `from AeroViz import reconstruct_mass, improve, mie, merge_psd, ...`.
- Three independent CI jobs: `quick` (dataProcess, 5 Python versions),
  `readers` (full rawDataReader pipeline, 2 Python versions), and a
  release-only `wheels` job that publishes 4 OS × 5 Python wheels +
  sdist to PyPI on tag push.

### Fix

- **chemistry**: `_basic()` previously did `df_all.columns = nam_lst`,
  which positionally renamed input columns. Inputs whose column order
  differed from `nam_lst` were silently mangled. Now: if all required
  species are present by name, reorder by name; fall back to the
  positional rename otherwise.
- **chemistry**: gas-phase species (NH3 / HNO3 / HCl) now correctly
  converted to µmol/m³ via molecular weights instead of going through
  `convert_mass_to_molar_concentration()` (which produces ppm via the
  ideal-gas law and was unit-mismatched with the particulate inputs).
- Reader test suite was reindexing raw pickles to a 2-year requested
  window for one day of fixture data, ballooning pickles to 500+ MB
  per instrument. Tight per-instrument `date_range` + session-scoped
  DataFrame cache: 9:42 → 14 s (40x), fixtures dir 7.4 GB → 403 MB.
- ISORROPIA II is invoked on macOS/Linux — was a cryptic
  `Exec format error` from the bundled Windows .exe; now just works
  natively.

### Refactor

- Tests reorganised into `tests/test_dataprocess/` so changes to
  post-processing modules don't trigger reader I/O tests. Markers
  (`reader`, `dataprocess`, `optical`, `slow`) registered for `pytest
  -m` filtering.
- Mie engine unification: `mie_theory.py` deleted, `mie.py` (formerly
  `_mie_sd.py`) is the sole vectorised Mie kernel.
  `calculate_mie_efficiencies()` now returns a 7-key dict with
  `Q_ext / Q_sca / Q_abs / g / Q_pr / Q_back / Q_ratio`.

## v0.1.17 (2025-12-14)

### Feat

- Implement QCFlagBuilder system for unified QC workflow
- Add QCRule dataclass for declarative QC rule definition
- Add pre_process.py for unified absorption/scattering coefficient calculation
- Unified QC_Flag column for all instrument data quality marking
- QC Summary output at end of processing with validation results

### Docs

- Update QC_Flag handling documentation for all instruments
- Clarify QC_Flag only in intermediate files, removed from final output
- Update RawDataReader processing flow documentation
- Simplify Technical Specifications table in instruments index

### Refactor

- Simplify rate calculation and remove deter_key dependency
- Unify QC output format across all instrument readers

## v0.1.16 (2025-02-20)

### BREAKING CHANGE

- Complete overhaul from v0.1.9.0 to v0.1.11

### Feat

- enhance rate calculation to use minimum rates across all determinant keys
- **workflow**: add unpublish.yml

### Fix

- repair TEOM parsing and optical scatter key errors
- improve time handling for instrument data and reporting
- improve aerosol data processing and quality control
- improve aerosol data processing and quality control
- RawDataReader and the ReaderLogger class to better handle different environments and edge cases

### Refactor

- **RawDataReader**: simplify configuration and unify output handling
