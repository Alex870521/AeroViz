# Data Levels (L0–L3)

> **Read this after your first read.** The frame `RawDataReader` hands back has
> been through four stages. This page says what each one did to your data:
> which columns were kept, where a value became NaN and why, and what is cached.
> How each stage works internally (the rules every reader follows, the
> step-by-step flow, the cache formats) is in the
> [RawDataReader Reference](reader-reference.md#level-rules).

## The four levels

The names follow satellite data levels (L1 = calibrated, L2 = retrieved +
quality, L3 = gridded), except that here the aggregation axis is **time**.

| Level | What it is | Where you see it | Cached |
|-------|-----------|------------------|:------:|
| **L0** | The vendor's raw files, exactly as the instrument wrote them | your data folder | — |
| **L1** | **Parsed.** Every column of the file kept, on the instrument's *native* time grid, over the files' own coverage. No quality judgement yet. | `_read_{inst}_raw.csv`, or `qc=False` | ✅ |
| **L2** | **Flagged + derived.** Adds `QC_Flag` (every rule that fired), `QC_Invalid` (the verdict) and derived columns (absorption, AAE, eBC, `sca_550`, SAE, …). **Nothing is deleted.** | `_read_{inst}_qc.csv` | ✅ |
| **L3** | **What you get.** Placed on the range you asked for, invalid rows set to NaN, `QC_Flag` / `QC_Invalid` dropped (the product files carry the numeric `QC_Code` / `QC_Valid` instead), averaged to `mean_freq`, rates and `df.attrs` stamped. | the returned frame, `output_{inst}.csv`, `report.json` | ❌ |

L1 and L2 are cached; L3 is recomputed on every call. That is why a cached read
still honours a new `start` / `end` / `mean_freq` / `fill_missing`.

## Why is a value NaN?

In the returned frame a NaN has one of four causes:

1. **No data** — the instrument recorded nothing at that time (a gap in the
   files, or padding out to the requested range with `fill_missing=True`).
2. **An error-severity QC rule fired** on that row — the whole row is set to
   NaN. Advisory (warning) flags do *not* remove data; which rules are advisory
   is listed under [Severity](reader-reference.md#severity-not-every-flag-is-fatal).
3. **An operator-declared outage** in `outlier.json` the `outliers` windows of
   a QC config (`qc='qc.yaml'`), or `QC(outliers=)`.
4. **Averaging** — with `mean_freq`, a bin whose every reading was NaN stays NaN.

To see *why* a row is empty, read the two numeric columns at the end of
`output_{inst}.csv` (SMPS / APS: `output_{inst}_stats.csv`), or pass
`include=('qc',)` to get them on the returned frame. `QC_Code` is a bit mask on one table for every instrument — `1` means
nothing was recorded, `2` Status Error, `4` Invalid Value and so on, summed when
several apply; `decode_qc(code)` spells it out and `df.attrs['qc_codes']` holds
the table ([all codes](../api/QualityControl.md#qc_code-and-qc_valid)). `QC_Valid` is the share of the row's native readings that were kept,
which is what tells an hour averaged from 15 readings from one averaged from
60. `_read_{inst}_qc.csv` (written with `Output(files='all')`) has the unmasked values with the rule names
(`QC_Flag`) and the verdict (`QC_Invalid`) at native resolution, and
`df.attrs['qc_rules']` the counts per rule with the code each reports under.
The SMPS / APS `_stats.csv` and the file written by
`aeroviz read --out` end with the same two columns; the dN/dS/dV distribution
files stay pure diameter matrices on the same index. How the acquisition / yield / total rates are computed is under
[Rates](reader-reference.md#rates).

!!! warning "`qc=False` returns L1, not \"the same data without filtering\""
    With `qc=False`, `__call__` returns the **L1** frame placed on the requested
    range and resampled to `mean_freq` if given — but no masking, no
    `outlier.json`, no report and no product file (SMPS / APS write no
    distribution or statistics file either). On a fresh parse `_QC` and `_process` still run
    and the L2 cache is still written; the switch only changes which frame
    comes back. Use it to inspect raw parsed data.
