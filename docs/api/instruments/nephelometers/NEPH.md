# TSI 3563 Integrating Nephelometer (NEPH)

The `NEPH` reader reads the TSI Model 3563 integrating nephelometer, which measures total and backscattering coefficients of aerosols at three wavelengths (450, 550 and 700 nm).

## At a glance

| | |
|---|---|
| Files | `.dat` |
| Native resolution | 5 min (detected per file) |
| QC rules | Status Error, No Data, Invalid Scat Value, Invalid Scat Rel, Insufficient |

## Quick start

```python
from AeroViz import RawDataReader

df = RawDataReader('NEPH', '/data/XX_NEPH',
                   start='2024-01-01', end='2024-01-31', mean_freq='1h')
df[['sca_550', 'SAE']].describe()
```

Common parameters (`qc`, `cache`, `output`, …) are in the
[RawDataReader guide](../../../guide/rawdatareader.md).

## Measurement parameters

The Nephelometer provides measurements at three wavelengths (TSI 3563 bands):

| Column | Wavelength | Description |
|--------|------------|-------------|
| B | 450 nm | Total scattering (blue) |
| G | 550 nm | Total scattering (green) |
| R | 700 nm | Total scattering (red) |
| BB | 450 nm | Backscattering (blue) |
| BG | 550 nm | Backscattering (green) |
| BR | 700 nm | Backscattering (red) |

## Output

`_process` runs `_scaCoe` on `B`, `G`, `R` (using the 450/550/700 nm bands)
to add `sca_550` and `SAE`, then re-attaches every non-scattering column.

| Column | Unit | Description |
|--------|------|-------------|
| B, G, R | Mm⁻¹ | Total scattering coefficients |
| BB, BG, BR | Mm⁻¹ | Backscattering coefficients |
| sca_550 | Mm⁻¹ | Scattering at 550 nm |
| SAE | - | Scattering Ångström Exponent (positive by convention) |
| RH | % | Relative humidity from the `Y` record |
| pressure | as exported | Pressure from the `Y` record |
| temp1, temp2 | as exported | Sample and inlet temperature from the `Y` record |
| status | - | Raw status code from the `Y` record, carried through unchanged |

Files written per read are listed in
[RawDataReader Reference §1](../../../guide/reader-reference.md#files-written).

## QC rules

<figure class="qc-flow" markdown="0">
<pre class="qc-flow-data" hidden>
[
  {"stage": "Level 0 · Raw files"},
  {"io": ["Raw files", "*.dat record files without a header: T rows hold the time, D rows the scattering, Y rows the instrument state."]},
  {"stage": "Level 1 · Parse and align"},
  {"box": ["Tidy", "Take the six scattering values from the D rows (NBXX mode, else NTXX) and multiply by 1e6 to get Mm⁻¹; drop repeated timestamps."]},
  {"box": ["Attach housekeeping", "RH, pressure, two temperatures and the status code come from the Y rows."]},
  {"stage": "Level 2 · Flag"},
  {"rule": ["Instrument status", "The status code is 0, or a code listed in ignored_status"], "sev": "error", "flag": "Status Error"},
  {"rule": ["Data present", "At least one of the six scattering channels holds a value"], "sev": "error", "flag": "No Data"},
  {"rule": ["Scattering range", "0 < scattering ≤ 2000 Mm⁻¹ on all six channels"], "sev": "error", "flag": "Invalid Scat Value"},
  {"rule": ["Wavelength order", "Total scattering does not rise from blue to green to red (not both B < G and G < R)"], "sev": "error", "flag": "Invalid Scat Rel"},
  {"rule": ["Hourly completeness", "The hour holds at least 50 % of the records it could (6 of 12)"], "sev": "advisory", "flag": "Insufficient"},
  {"box": ["Derive", "SAE from a log-log fit over B, G and R (450, 550, 700 nm), then the scattering coefficient at 550 nm."]},
  {"stage": "Level 3 · Product"},
  {"box": ["Blank the invalid rows", "A row that failed an error rule becomes NaN. Advisory flags keep their values. Both are recorded per row in QC_Code."]},
  {"io": ["Data product", "output_neph.csv at the native 5 min, or averaged with mean_freq."]}
]
</pre>
</figure>

How flags combine and why advisory rules keep the data: [QC machinery](../../../guide/reader-reference.md#2-qc-machinery). The flow reads top to bottom, but every rule is tested on every row.

| Rule | Condition | Severity |
|------|-----------|----------|
| **Status Error** | `status` ≠ 0 and not NaN (see [Status & error codes](#status-error-codes)) | error |
| **No Data** | all six scattering columns (`B`, `G`, `R`, `BB`, `BG`, `BR`) are NaN | error |
| **Invalid Scat Value** | any scattering column ≤ 0 or > 2 000 Mm⁻¹ (`MIN_SCAT_VALUE` / `MAX_SCAT_VALUE`) | error |
| **Invalid Scat Rel** | `B < G` **and** `G < R` — inverted wavelength dependence (expected Blue > Green > Red at 450 / 550 / 700 nm) | error |
| **Insufficient** | an hour holds < 50 % of the points it could have held at the detected frequency (edge hours scaled by coverage) | advisory (`WARNING`) — recorded, data kept |

SAE and `sca_550` are computed in `_process` after QC, not checked by a rule.

## Status & error codes

Column `status` (from `Y` record field 9), mode `numeric` with `ok_value=0`
(see
[status modes](../../../guide/reader-reference.md#3-how-a-status-judgement-is-made)):
a row is an error when the status is not `0` and not NaN. Only `0` (normal
operation) is defined; there is no register table, so
`df.attrs['status_conditions']` is not produced. A missing status column is
logged by `check_status_columns` and leaves the rule inert.

To treat a code as OK, whitelist its numeric value:

```python
from AeroViz import RawDataReader, QC

RawDataReader('NEPH', path, qc=QC(ignored_status=[4]))
```

## Notes

- Provides information about aerosol optical properties and size distribution
- Supports both normal and total scattering modes
- The wavelength dependence of aerosol scattering is summarised by `SAE` (≈ 1–2 for fine-mode, ≈ 0 for coarse particles)

## Raw format

| Time Record Format | T | YYYY | MM | DD | HH | NN | SS |
|:------------------:|:-:|:----:|:--:|:--:|:--:|:--:|:--:|
|      Example       | T | 2022 | 05 | 08 | 13 | 29 | 22 |

| Data Record Format | D | mode | time |    B     |    G     |    R     |    BB    |    GB    |    RB    |
|:------------------:|:-:|:----:|:----:|:--------:|:--------:|:--------:|:--------:|:--------:|:--------:|
|      Example       | D | NBXX | 2258 | 7.527e-5 | 6.984e-5 | 4.275e-5 | 6.821e-6 | 1.070e-5 | 5.130e-6 |

| Auxiliary Record Format | Y |  x  | pressure | Sample Temp | Inlet Temp |  RH  | lamp voltage | lamp current | BNC voltage | Status |
|:-----------------------:|:-:|:---:|:--------:|:-----------:|:----------:|:----:|:------------:|:------------:|:-----------:|:------:|
|         Example         | Y | 348 |   973    |    302.8    |    300     | 91.2 |     12.5     |     5.7      |      2      |  0000  |

- File pattern: `*.dat` (raw data file, record-oriented, no header)
- Native frequency: `5min` (config fallback; the grid actually used is
  detected per file and reported as `df.attrs['raw_freq']`)
- Record types, identified by column 0:
    - `T` records: Timestamp information
    - `D` records: Scattering measurements
    - `Y` records: Status and RH information

### Parse recipe

- `read_csv(header=None, names=range(11))`, then grouped by the record type
  in column 0
- `T` = timestamp: `YYYY MM DD HH MM SS` across columns 1–6, zero-padded and
  concatenated, parsed as `%Y%m%d%H%M%S`
- `D` = data: the `NBXX` (normal scattering) sub-group is used, falling back
  to `NTXX` (total scattering); columns 3–8 × 1e6 → `B`, `G`, `R`, `BB`,
  `BG`, `BR` in Mm⁻¹
- `Y` = state: column 2 pressure, 3 temp1 (sample temperature), 4 temp2
  (inlet temperature), 5 RH, **9 status** (e.g. `0000`, coerced to a
  nullable integer). Column 1 (total counts) and column 8 (status hex) are
  present in the file but not read.
- A file containing a record type outside `{B, G, R, D, T, Y, Z}` is skipped
  with a warning naming the offending rows

**Quirk:** `Y`-row fields are attached to the data frame **positionally**
(`.values`), so a file with unequal `D` and `Y` counts misaligns or raises.

## API reference

::: AeroViz.rawDataReader.script.NEPH.Reader
    options:
      show_root_heading: true
      heading_level: 3
      members: false
