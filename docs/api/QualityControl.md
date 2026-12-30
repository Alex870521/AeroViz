# Quality Control

`QualityControl` (`AeroViz/rawDataReader/core/qc.py`) holds the statistical
filters the readers' QC rules are built from, and `QCRule` / `QCFlagBuilder`
turn a list of rules into the `QC_Flag` / `QC_Invalid` columns, which the output
product reports as [`QC_Code` / `QC_Valid`](#qc_code-and-qc_valid).

How rules, severities, the verdict and the summary fit together is explained
once, in [RawDataReader Reference §2](../guide/reader-reference.md#2-qc-machinery);
the per-instrument rule lists live on each
[instrument page](instruments/index.md). This page covers calling the filters
directly on your own data.

## Declaring a rule

```python
from AeroViz.rawDataReader.core import QCRule

QCRule(
    name='Invalid BC',
    condition=lambda df: (df['BC6'] <= 0) | (df['BC6'] > 20000),   # True where the row FAILS
    description='BC outside 0-20000 ng/m³',
    # severity='error' is the default: the row is masked to NaN in the output
)

QCRule(
    name='Below MDL',
    condition=lambda df: df['Thermal_OC'] <= 0.3,
    description='At or below the method detection limit',
    severity='warning',   # advisory: recorded and logged, value kept
)
```

`QCFlagBuilder.apply(df)` evaluates every rule as a vectorised mask and writes
`QC_Flag` (every rule that fired, comma-joined, or `"Valid"`) and `QC_Invalid`
(`True` iff an `'error'` rule fired). `get_summary(df)` reports count and
percentage per rule plus the `Valid` and `Usable` totals. Reclassify a rule per
run with `RawDataReader(..., qc=QC(severity={'Insufficient': 'error'}))`.

## QC_Code and QC_Valid

`QC_Flag` and `QC_Invalid` are text and a boolean, kept at native resolution
for inspection. The output product carries two numeric columns instead, so a
table people do arithmetic on stays numeric: they end `output_{inst}.csv`, and
`include=('qc',)` puts them on the returned frame.

`QC_Code` is a bit mask on one table shared by every instrument. Each rule
reports under one category; several categories in one row add up
(`6` = Status Error + Invalid Value). The code says which kind of problem, and
`df.attrs['qc_rules']` names the exact rule. A rule of a reader written outside
this package, which the table does not know, reports as Diagnostic.

| Code | Category | Meaning | Rules that report under it (besides one of the same name) |
|---:|---|---|---|
| 0 | Valid | no rule fired | — |
| 1 | No Data | nothing was recorded (gap, outage, padding); QC removed nothing | — (set where the row holds no reading) |
| 2 | Status Error | the instrument reported a fault | `Instrument Error` |
| 4 | Invalid Value | value is physically impossible or outside the plausible range | `Invalid BC`, `Invalid Number Conc`, `Invalid Scat Value`, `Invalid Conc`, `Invalid Carbon`, `Non-positive`, `No Output`, `Negative`, `Negative Conc` |
| 8 | Above Range | above the instrument's measurement range | `Above MR`, `CPC Over-range`, `Upscale Warning` |
| 16 | Below Detection | below the detection limit, or uncertainty too large | `Below MDL`, `High Uncertainty`, `Below Hourly Limit` |
| 32 | Spike | sudden jump or excessive noise | `High Noise`, `Held Step` |
| 64 | Inconsistent | quantities of the same row contradict each other | `Invalid AAE`, `Invalid Scat Rel`, `NV > Total`, `Hourly NV > Total`, `Ion Balance`, `Mass Closure` |
| 128 | Incomplete | the record is partial (missing main field, truncated scan) | `Missing Main`, `Missing OC`, `Truncated Scan`, `Impactor Cutoff` |
| 256 | Insufficient | too few readings in the hour | `Insufficient`, `Short Sampling` |
| 512 | Diagnostic | an instrument diagnostic is off while the status is clean | `Event 4 High`, `DMA Water Ingress`, `Internal Std Drift`, `Tape Error` |
| 1024 | Calibration | calibration or maintenance mode | `Calibration Mode` |
| 2048 | Operator Outage | a window the operator declared bad | — (set from the outage windows, not by a rule) |

The values are a fixed contract: a file written today decodes the same way
later, so a code is never renumbered or reused. Bits 12–15 (4096–32768) are
reserved for categories added in the future.

`QC_Valid` is the share of the row's native readings that hold a kept value,
from 0 to 1. With `mean_freq`, `QC_Code` is the OR over the period ("this
happened at some point in it") and `QC_Valid` says how much of the period
survived.

```python
from datetime import datetime
from AeroViz import RawDataReader, decode_qc

df = RawDataReader('AE33', '/data/XX_AE33',
                   start=datetime(2024, 1, 1), end=datetime(2024, 1, 31),
                   include=('qc',))

decode_qc(6)                      # 'Status Error, Invalid Value'
df['why'] = decode_qc(df['QC_Code'])          # a Series in, a Series out
status_fault = (df['QC_Code'] & 2) > 0        # rows with a Status Error
df.attrs['qc_codes']                          # the table above, as rows
```

## Filters

```python
from AeroViz.rawDataReader.core.qc import QualityControl
import numpy as np

qc = QualityControl()
```

### Statistical outliers

```python
cleaned = qc.n_sigma(df, std_range=3)                 # N standard deviations
cleaned = qc.iqr(df)                                  # interquartile range
cleaned = qc.iqr(df, log_dist=True)                   # IQR on log-transformed data
cleaned = qc.time_aware_rolling_iqr(df, window_size='24h', iqr_factor=3.0, min_periods=5)
```

### Trend-aware outliers

```python
outlier_mask = qc.bidirectional_trend_std_QC(
    df, window_size='6h', std_factor=3.0, trend_window='30min', trend_factor=2.0)
final_df = df.where(~outlier_mask, np.nan)
```

### Spikes

```python
spike_mask = qc.spike_detection(df['PM_Total'])       # change > 3 × median |Δ|, or a sharp up-down reversal
spike_mask = qc.isolated_spike_detection(             # one record far from both neighbours
    df, min_change={'Thermal_OC': 5, 'Thermal_EC': 3}, min_ratio=2)
```

### Instrument status

`filter_error_status` supports four `status_type` modes — `bitwise` (AE33,
AE43, BC1054, MA350, TEOM), `numeric` (Aurora, NEPH), `text` (SMPS) and
`binary_string` (APS). `ignored_values` is the whitelist that `RawDataReader`
exposes as `QC(ignored_status=)`, interpreted in the active mode; see
[status modes](../guide/reader-reference.md#3-how-a-status-judgement-is-made).

```python
# bitwise: drop one warning bit from the error definition
# (e.g. ignore the TEOM "Dryer A" status bit 0x20000000)
error_mask = qc.filter_error_status(
    df, error_codes=[1 << b for b in range(32)],
    status_column='status', status_type='bitwise',
    ignored_values=[536870912],
)

# bitwise with special codes (AE33-style)
error_mask = qc.filter_error_status(
    df, error_codes=[1, 2, 4, 16, 32], special_codes=[1024, 2048, 4096])

# text: whitelist comma-split tokens (SMPS)
error_mask = qc.filter_error_status(
    df, status_column='Instrument Errors', status_type='text',
    ok_value='', ignored_values=['Low aerosol flow', 'Neutralizer not active'],
)
qc_df = df.where(~error_mask, np.nan)
```

### Completeness

```python
# fraction of the points an hour could hold at the given frequency
completeness_mask = qc.hourly_completeness_QC(df, freq='6min', threshold=0.75)
```

## API

::: AeroViz.rawDataReader.core.qc.QualityControl
    options:
        show_source: false
        show_bases: false
        show_inheritance_diagram: false
        members_order: source
        show_if_no_docstring: false
        filters:
            - "!^_"
        docstring_section_style: table
        heading_level: 3
        show_signature_annotations: true
        separate_signature: true
        group_by_category: true
        show_category_heading: true

## Related

- [AbstractReader](AbstractReader.md) — the base class that calls these filters
- [RawDataReader](RawDataReader/index.md) — the factory with `qc=` (`QC(severity=..., ignored_status=...)`)
