# Aurora Integrating Nephelometer

The Aurora is an integrating nephelometer used for measuring light scattering properties of aerosols at multiple wavelengths.

## At a glance

| | |
|---|---|
| Files | `.csv` |
| Native resolution | 1 min (detected per file) |
| QC rules | Status Error, No Data, Invalid Scat Value, Invalid Scat Rel, Insufficient |

## Quick start

```python
from AeroViz import RawDataReader

df = RawDataReader('Aurora', '/data/XX_Aurora',
                   start='2024-01-01', end='2024-01-31', mean_freq='1h')
df[['sca_550', 'SAE']].describe()
```

Common parameters (`qc`, `cache`, `output`, …) are in the
[RawDataReader guide](../../../guide/rawdatareader.md).

## Measurement parameters

The Aurora provides measurements at three wavelengths (Ecotech Aurora 3000
bands, as used by the SAE / `sca_550` computation):

| Column | Wavelength | Description |
|--------|------------|-------------|
| B | 450 nm | Total scattering (blue) |
| G | 525 nm | Total scattering (green) |
| R | 635 nm | Total scattering (red) |
| BB | 450 nm | Backscattering (blue) |
| BG | 525 nm | Backscattering (green) |
| BR | 635 nm | Backscattering (red) |

## Output

`_process` runs `_scaCoe` on `B`, `G`, `R` (using the 450/525/635 nm bands)
to add `sca_550` and `SAE`, then re-attaches every non-scattering column.

| Column | Unit | Description |
|--------|------|-------------|
| B, G, R | Mm⁻¹ | Total scattering coefficients |
| BB, BG, BR | Mm⁻¹ | Backscattering coefficients |
| sca_550 | Mm⁻¹ | Scattering at 550 nm |
| SAE | - | Scattering Ångström Exponent (positive by convention) |
| T1, T2, RH, P, Status (from `S1`), S2, … | as exported | All other source columns, carried through unchanged |

Files written per read are listed in
[RawDataReader Reference §1](../../../guide/reader-reference.md#files-written).

## QC rules

<figure class="qc-flow" markdown="0">
<pre class="qc-flow-data" hidden>
[
  {"stage": "Level 0 · Raw files"},
  {"io": ["Raw files", "*.csv exports, one row per record with the timestamp in the first column."]},
  {"stage": "Level 1 · Parse and align"},
  {"box": ["Tidy", "Rename the scattering columns to B, G, R, BB, BG, BR and the status column (S1 on the Ecotech export) to Status; drop rows with a repeated or unreadable timestamp."]},
  {"stage": "Level 2 · Flag"},
  {"rule": ["Instrument status", "Status is 0, or a code listed in ignored_status"], "sev": "error", "flag": "Status Error"},
  {"rule": ["Data present", "At least one of the six scattering channels holds a value"], "sev": "error", "flag": "No Data"},
  {"rule": ["Scattering range", "0 < scattering ≤ 2000 Mm⁻¹ on all six channels"], "sev": "error", "flag": "Invalid Scat Value"},
  {"rule": ["Wavelength order", "Total scattering does not rise from blue to green to red (not both B < G and G < R)"], "sev": "error", "flag": "Invalid Scat Rel"},
  {"rule": ["Hourly completeness", "The hour holds at least 50 % of the records it could (30 of 60)"], "sev": "advisory", "flag": "Insufficient"},
  {"box": ["Derive", "SAE from a log-log fit over B, G and R (450, 525, 635 nm), then the scattering coefficient at 550 nm."]},
  {"stage": "Level 3 · Product"},
  {"box": ["Blank the invalid rows", "A row that failed an error rule becomes NaN. Advisory flags keep their values. Both are recorded per row in QC_Code."]},
  {"io": ["Data product", "output_aurora.csv at the native 1 min, or averaged with mean_freq."]}
]
</pre>
</figure>

How flags combine and why advisory rules keep the data: [QC machinery](../../../guide/reader-reference.md#2-qc-machinery). The flow reads top to bottom, but every rule is tested on every row.

| Rule | Condition | Severity |
|------|-----------|----------|
| **Status Error** | `Status` ≠ 0 and not NaN (see [Status & error codes](#status-error-codes)) | error |
| **No Data** | all six scattering columns (`B`, `G`, `R`, `BB`, `BG`, `BR`) are NaN | error |
| **Invalid Scat Value** | any scattering column ≤ 0 or > 2 000 Mm⁻¹ (`MIN_SCAT_VALUE` / `MAX_SCAT_VALUE`) | error |
| **Invalid Scat Rel** | `B < G` **and** `G < R` — inverted wavelength dependence (physically blue should scatter most) | error |
| **Insufficient** | an hour holds < 50 % of the points it could have held at the detected frequency (edge hours scaled by coverage) | advisory (`WARNING`) — recorded, data kept |

SAE and `sca_550` are computed in `_process` after QC, not checked by a rule.

## Status & error codes

Column `Status` (after the rename in [Raw format](#raw-format)), mode `numeric` with `ok_value=0`
(see
[status modes](../../../guide/reader-reference.md#3-how-a-status-judgement-is-made)):
a row is an error when the status is not `0` and not NaN. Only `0` (normal
operation, ambient sampling) is defined; there is no register table, so
`df.attrs['status_conditions']` is not produced. A missing status column is
logged by `check_status_columns` and leaves the rule inert.

**`S1` is the status.** The production CSV contains none of the *obvious*
status names — the status is `S1`. Evidence from 120 one-minute scans
(2025-01-01): `S1 ∈ {0, 4}`; the 17 rows with `S1 == 4` are **contiguous**
(00:06–00:22) and their scattering decays 185 → 0.78 Mm⁻¹ while `S1 == 0`
rows average 193 Mm⁻¹ — the signature of the **zero/span check**, where the
instrument samples filtered air. Those rows pass the 0–2000 range check, so
before `S1` was recognised they were averaged into ambient means: on that
fixture, dropping them raises the green-channel mean from 170.8 to
193.2 Mm⁻¹, a **13 % low bias** removed.

**`S2`** moves in step (`0x07` while ambient, `0xAB`/`0xA8` during the
check) and is evidently a bitfield. Its bits are **not** decoded — no manual
to hand, and guessing bit meanings would be worse than leaving it as data. It
is carried through to the output unchanged.

To treat a code as OK (for example if a site wants the zero/span rows kept),
whitelist its numeric value:

```python
from AeroViz import RawDataReader, QC

RawDataReader('Aurora', path, qc=QC(ignored_status=[4]))
```

## Notes

- Provides real-time measurement of aerosol scattering
- Same QC rules as NEPH nephelometer
- The wavelength dependence of aerosol scattering is summarised by `SAE` (≈ 1–2 for fine-mode, ≈ 0 for coarse particles)

## Raw format

- File pattern: `*.csv`
- Native frequency: `1min` (config fallback; the grid actually used is
  detected per file and reported as `df.attrs['raw_freq']`)
- Timestamp column: the first column (`Data_Time` on the production Ecotech
  export, `Date / time local` on others), used as the index and coerced to
  datetime; `Raw_Data_Time` is dropped as redundant
- Column naming conventions (all are rewritten to the standard names below):
    - `0°σspB`, `0°σspG`, `0°σspR` → `B`, `G`, `R`; `90°σspB`, `90°σspG`,
      `90°σspR` → `BB`, `BG`, `BR`
    - `Blue`, `Green`, `Red` → `B`, `G`, `R`; `B_Blue`, `B_Green`, `B_Red` →
      `BB`, `BG`, `BR`
    - the production CSV layout is `Data_Time, Raw_Data_Time, Red, Green,
      Blue, B_Red, B_Green, B_Blue, T1, T2, RH, P, S1, S2`
- Every other source column (`T1`, `T2`, `RH`, `P`, `S2`, …) is kept

### Parse recipe

- `read_csv(low_memory=False, index_col=0)`; column names are stripped of
  surrounding spaces before the aliases are applied
- The first column found among `Status`, `status`, `Error`, `error`, `Flag`,
  `flag`, **`S1`** is renamed to `Status`
- Rows with an unparseable or duplicated timestamp are dropped

## API reference

::: AeroViz.rawDataReader.script.Aurora.Reader
    options:
      show_root_heading: true
      heading_level: 3
      members: false
