# In-situ Gas and Aerosol Composition Monitor (IGAC)

The IGAC monitor provides real-time measurements of water-soluble inorganic ions in particulate matter.

## At a glance

| | |
|---|---|
| Files | `.csv` |
| Native resolution | 1 h (detected per file) |
| QC rules | Mass Closure, Missing Main, Above MR, Ion Balance |

## Quick start

```python
from AeroViz import RawDataReader

df = RawDataReader('IGAC', '/data/XX_IGAC',
                   start='2024-01-01', end='2024-01-31', mean_freq='1h')
df[['SO42-', 'NO3-', 'NH4+']].describe()
```

Common parameters (`qc`, `cache`, `output`, …) are in the
[RawDataReader guide](../../../guide/rawdatareader.md).

## Measurement Parameters

The IGAC provides measurements of water-soluble ions:

### Cations

| Ion | Unit | Description |
|-----|------|-------------|
| Na+ | µg/m³ | Sodium |
| NH4+ | µg/m³ | Ammonium |
| K+ | µg/m³ | Potassium |
| Mg2+ | µg/m³ | Magnesium |
| Ca2+ | µg/m³ | Calcium |

### Anions

| Ion | Unit | Description |
|-----|------|-------------|
| Cl- | µg/m³ | Chloride |
| NO2- | µg/m³ | Nitrite |
| NO3- | µg/m³ | Nitrate |
| PO43- | µg/m³ | Phosphate |
| SO42- | µg/m³ | Sulfate |

The vendor specification lists `PO43-` (and the gas `HF` / ion `F-`) as **not
measured** — their detection limit is `None` — so although `PO43-` is in the
reader's `ANION_COLUMNS`, it is not among the species the reader keeps (see
Output).

## Output

L2 carries the 14 MDL species present in the file, gases included. Other
columns of the export (including `PM2.5`, which is consulted for `Mass Closure`
only) are not carried.

| Column | Unit | Description |
|--------|------|-------------|
| Na+, NH4+, K+, Mg2+, Ca2+ | µg/m³ | Cation concentrations |
| Cl-, NO2-, NO3-, SO42- | µg/m³ | Anion concentrations (`PO43-` is not measured and is dropped) |
| HCl, HNO2, HNO3, G-SO2, NH3 | µg/m³ | Gas-phase species |

Files written per read are listed in
[RawDataReader Reference §1](../../../guide/reader-reference.md#files-written).

## QC rules

<figure class="qc-flow" markdown="0">
<pre class="qc-flow-data" hidden>
[
  {"stage": "Level 0 · Raw files"},
  {"io": ["Raw files", "*.csv hourly exports with one header row; the first column is the timestamp."]},
  {"stage": "Level 1 · Parse and align"},
  {"box": ["Tidy", "Strip spaces from the column names, read - as missing, coerce every column to numeric, drop repeated and unreadable timestamps."]},
  {"stage": "Level 2 · Flag"},
  {"box": ["Select species", "Keep the species that have a detection limit in the vendor specification: nine ions and five gases. PM2.5 is read for the mass check only."]},
  {"rule": ["Mass closure", "Sum of the aerosol ions ≤ PM2.5 (always passes when the file has no PM2.5 column)"], "sev": "error", "flag": "Mass Closure"},
  {"rule": ["Main ions present", "NH4+, SO42- and NO3- all have a value (passes when one of the three columns is not in the file)"], "sev": "error", "flag": "Missing Main"},
  {"rule": ["Measurement range", "Every species ≤ its measurement range (200 or 300 µg/m³)"], "sev": "error", "flag": "Above MR"},
  {"rule": ["Ion balance", "Cation/anion equivalent ratio exists and lies within Q1 − 1.5 IQR to Q3 + 1.5 IQR of the read"], "sev": "error", "flag": "Ion Balance"},
  {"stage": "Level 3 · Product"},
  {"box": ["Blank the invalid rows", "A row that failed an error rule becomes NaN. The flags are recorded per row in QC_Code."]},
  {"io": ["Data product", "output_igac.csv at the native 1 h, or averaged with mean_freq."]}
]
</pre>
</figure>

How flags combine and why advisory rules keep the data: [QC machinery](../../../guide/reader-reference.md#2-qc-machinery). The flow reads top to bottom, but every rule is tested on every row.

| Rule | Condition | Severity |
|------|-----------|----------|
| `Mass Closure` | Σ *aerosol ions* (`Na+ NH4+ K+ Mg2+ Ca2+ Cl- NO2- NO3- SO42-` present) > `PM2.5`, when a `PM2.5` column exists — gases are not part of the PM budget; without `PM2.5` the rule never fires | error |
| `Missing Main` | any of `NH4+`, `SO42-`, `NO3-` is NaN (only evaluated when all three columns exist) | error |
| `Above MR` | any species above its stated measurement range (`reader.MR`) | error |
| `Ion Balance` | cation/anion ratio in **equivalents** (Σ cation µeq/m³ ÷ Σ anion µeq/m³, `Reader.ion_balance_ratio`) outside **1.5 × IQR** (`QualityControl.iqr` on the ratio; an already-missing ratio also counts) | error |

Cation and anion sums use the columns of `CATION_COLUMNS` / `ANION_COLUMNS`
that are present, each divided by its equivalent weight (`EQUIVALENT_WEIGHTS`,
molar mass ÷ |charge|) to turn µg/m³ into µeq/m³; a zero anion sum gives a NaN
ratio. A file with no cation or no anion columns at all skips the rule. Until
0.7.1 the ratio was taken in mass, which moves with the ion mix even when the
charges balance (1 µg of SO₄²⁻ carries 2/96.06 µeq, 1 µg of NH₄⁺ 1/18.04 µeq).

### Detection limits and measurement ranges

`reader.MDL` and `reader.MR` come from `meta['IGAC']` in
`config/supported_instruments.py` — the
[vendor specification](https://www.yangyao-env.com/web/product/product_in2.jsp?pd_id=PD1640151884502),
17 species covering **gases and aerosol ions**. This is the single source of
truth; the reader used to carry a second, disagreeing copy of the 9 aerosol
ions. `reader.MDL` drops the three whose limit is `None` (HF, F⁻, PO₄³⁻ — not
measured), and that **14-species** list is what the reader keeps and checks;
`reader.MR` is the spec's range table as-is (only PO₄³⁻ is `None` there).

| Species | MDL (µg/m³) | MR (µg/m³) |
|---------|-------------|------------|
| HF | None (not measured) | 200 |
| HCl | 0.05 | 200 |
| HNO2 | 0.01 | 200 |
| HNO3 | 0.05 | 200 |
| G-SO2 | 0.05 | 200 |
| NH3 | 0.1 | 300 |
| Na+ | 0.05 | 300 |
| NH4+ | 0.08 | 300 |
| K+ | 0.08 | 300 |
| Mg2+ | 0.05 | 300 |
| Ca2+ | 0.05 | 300 |
| F- | None (not measured) | 300 |
| Cl- | 0.05 | 300 |
| NO2- | 0.05 | 300 |
| NO3- | 0.01 | 300 |
| PO43- | None (not measured) | None |
| SO42- | 0.05 | 300 |

### Below MDL is a diagnostic, not a flag

The log reports, per species, what fraction of it sits below its detection
limit, worst first (`log_below_mdl`). With 14 species a per-column count says
more than one row-level flag — and because a non-`Valid` flag NaNs the whole row
at L3, a row-level `Below MDL` would delete every other species measured in
that hour. A below-MDL value is a valid measurement of a low concentration;
above-MR is different — it is outside what the instrument can report — so that
one *is* flagged.

## Status & error codes

None. The export carries no status register; see
[status modes](../../../guide/reader-reference.md#3-how-a-status-judgement-is-made)
for the readers that do evaluate one.

## Notes

- Critical for secondary inorganic aerosol analysis
- Significant contributor to PM2.5 mass
- Comprehensive quality control procedures
- Ion balance validation ensures data integrity
- Main ion species (NH4+, SO42-, NO3-) typically dominate

## Raw format

- File pattern: `*.csv`
- Native frequency: `1h`
- Encoding: `utf-8-sig` (a BOM is tolerated), undecodable bytes ignored
- Header layout: a single header row; the first column is the timestamp and
  becomes the index (`read_csv(parse_dates=True, index_col=0, na_values='-')`)
- Data structure:
    - Datetime index
    - Ion concentration columns (aerosol ions) and gas columns
    - PM2.5 mass concentration (used by `Mass Closure` when present)
    - Special values: `-` treated as NA

### Parse recipe

1. Column names are stripped of surrounding spaces.
2. Every column is coerced to numeric (`errors='coerce'`).
3. Duplicate and NaT indices are removed.

## API reference

::: AeroViz.rawDataReader.script.IGAC.Reader
    options:
      show_root_heading: true
      heading_level: 3
      members: false
