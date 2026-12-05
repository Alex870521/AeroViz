# QC Settings and Reports

What `RawDataReader` reports about the quality checks it ran, and how to change
them: per run, or from one configuration file for a whole station network.
The rules themselves are listed on each [instrument page](../api/instruments/index.md);
how flags combine is in the [Reader Reference](reader-reference.md#2-qc-machinery).

## QC Report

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

## QC from a configuration file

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
    XX: {thresholds: {MAX_BC: 9000}, ignored_status_errors: [32]}
SMPS:
  stations:
    YY: {ignored_status_errors: [Low aerosol flow, Neutralizer not active]}
```

```python
df = RawDataReader('AE33', '/data/XX_AE33', start=start, end=end, qc='qc.yaml')
df.attrs['qc_config']      # {'source': 'qc.yaml', 'thresholds': {'MAX_BC': 9000}, ...}
```

Precedence is `defaults` < instrument < `stations[<station>]` < explicit
keyword arguments, where the station is the first two letters of the folder
name (`XX_AE33` → `XX`), the same rule as `df.attrs['station']`. Whitelists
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

## Write a QC report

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
