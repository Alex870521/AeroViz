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
| **L3** | **What you get.** Placed on the range you asked for, invalid rows set to NaN, QC columns dropped, averaged to `mean_freq`, rates and `df.attrs` stamped. | the returned frame, `output_{inst}.csv`, `report.json` | ❌ |

L1 and L2 are cached; L3 is recomputed on every call. That is why a cached read
still honours a new `start` / `end` / `mean_freq` / `fill_missing`.

## Why is a value NaN?

In the returned frame a NaN has one of four causes:

1. **No data** — the instrument recorded nothing at that time (a gap in the
   files, or padding out to the requested range with `fill_missing=True`).
2. **An error-severity QC rule fired** on that row — the whole row is set to
   NaN. Advisory (warning) flags do *not* remove data; which rules are advisory
   is listed under [Severity](reader-reference.md#severity-not-every-flag-is-fatal).
3. **An operator-declared outage** in `outlier.json` or the `outliers` windows of
   `qc_config=`.
4. **Averaging** — with `mean_freq`, a bin whose every reading was NaN stays NaN.

To see *which* rule removed a row, open `_read_{inst}_qc.csv` (values, `QC_Flag`
and `QC_Invalid` side by side), or look at `df.attrs['qc_rules']` for counts
per rule. How the acquisition / yield / total rates are computed is under
[Rates](reader-reference.md#rates).

!!! warning "`qc=False` returns L1, not \"the same data without filtering\""
    With `qc=False`, `__call__` returns the **L1** frame placed on the requested
    range and resampled to `mean_freq` if given — but no masking, no
    `outlier.json`, no report. On a fresh parse `_QC` and `_process` still run
    and the L2 cache is still written; the switch only changes which frame
    comes back. Use it to inspect raw parsed data.
