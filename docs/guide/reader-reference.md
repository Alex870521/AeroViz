# RawDataReader Reference

> **What this page is.** The single reference for how `RawDataReader` works
> under the hood: the pipeline stages and the files they write, the QC
> machinery, how an instrument's status register is judged, the full `QC_Flag`
> vocabulary, and one table per instrument giving its raw format, status
> semantics and QC rules.
>
> It also holds the level rules (R1–R6), the step-by-step execution flow and
> the caching semantics (§8–§10). You do not need it to *use* the reader —
> start with [RawDataReader Usage](rawdatareader.md); the level model that
> frames everything here is [Data Levels (L0–L3)](data-levels.md). Come here when a
> file will not parse, when `Status Error` fires on every row (or never fires),
> when you want to know exactly what a flag means, or when you are adding a
> reader or a rule.

---

## 1. Pipeline at a glance

```
RawDataReader(inst, path, start=…, end=…, mean_freq=…, qc=True)
        │
        ▼
 ┌─ L1  _raw_reader ───────────────────────────────────────────────────┐
 │  one parser per instrument, per file · every source column kept     │
 │  native frequency detected per file · scan groups partitioned       │
 │  stray dates flagged · rows snapped to the native grid              │
 └─────────────────────────────────────────────────────────────────────┘
        │  _read_{inst}_raw.pkl / .csv                    ← cache
        ▼
 ┌─ L2  _QC  →  _process ──────────────────────────────────────────────┐
 │  QCFlagBuilder evaluates every QCRule → QC_Flag  ("Valid" | names)  │
 │                                       → QC_Invalid (verdict)        │
 │  _process derives abs / AAE / eBC / sca_550 / SAE /                 │
 │  Volatile_Fraction, and may add late rules (Invalid AAE)            │
 └─────────────────────────────────────────────────────────────────────┘
        │  _read_{inst}_qc.pkl / .csv                     ← cache
        ▼  ─────────────────── cache boundary ───────────────────
 ┌─ L3  __call__ ──────────────────────────────────────────────────────┐
 │  place on the requested range (fill_missing) · apply outlier.json   │
 │  QC_Invalid rows → NaN · drop QC_Flag + QC_Invalid                  │
 │  _generate_report (rates, timeline) · resample(mean_freq) · _stamp  │
 └─────────────────────────────────────────────────────────────────────┘
        │  output_{inst}.csv · report.json · SMPS/APS sidecars · {inst}.log
        ▼
   returned DataFrame (+ df.attrs)
```

Everything above the cache boundary is skipped on a cache hit; everything below
it runs on every call, which is why a cached read still honours the current
`start` / `end` / `fill_missing` / `mean_freq`. A second, per-file cache
(`cache=Cache(mode='incremental', dir=...)`) sits inside the first box: unchanged raw
files are loaded instead of parsed, everything after the merge runs as usual
(see [§10](#caching-semantics)). The step-by-step version, with
the invariants each step must respect, is in
[§9 Execution flow](#execution-flow).

### Files written

```
{inst}_outputs/                       # next to the raw files; Output(dir=...) overrides
                                      # folder and file stems are lower-case (ae33_outputs/output_ae33.csv);
                                      # only the log keeps the reader's case (AE33.log)
├── _read_{inst}_raw.pkl              # L1 — parsed, all columns, native grid
├── _read_{inst}_qc.pkl               # L2 — + QC_Flag, QC_Invalid (flag and value side by side)
│                                     #   both also as .csv with Output(files='all') / 'intermediate'
├── output_{inst}.csv                 # L3 — what the call returns, + QC_Code / QC_Valid
│                                     #   SMPS / APS name it output_{inst}_dNdlogDp.csv: diameters only
├── output_{inst}_stats.csv           # SMPS / APS only: psd_stats output, + QC_Code / QC_Valid
├── output_{inst}_dSdlogDp.csv        # SMPS / APS only, off by default: the other two weightings,
├── output_{inst}_dVdlogDp.csv        #   with Output(files='all') / 'surface' / 'volume'
├── output_{inst}_element_reliability.csv   # Xact only: per-element quantitative / semi / below-detection
├── report.json                       # rates per period + up/down timeline
└── {inst}.log                        # parse warnings, dropped files, QC summary
```

`Output(split='month'|'year')` writes each CSV product per period
(`output_{inst}_2026-10.csv`) and leaves unchanged files untouched.
`Output(prefix=...)` renames the `output_{inst}` stem and `Output(files=...)`
picks the files; `Cache(keep_pkl=False)` drops the pickles.

### What a column goes through

| Stage | AE33 example | APS example |
|---|---|---|
| `_raw_reader` (L1) | BC1–BC7, ATN, Flow, Status, … | size bins (0.5–20 µm) + metadata |
| `_QC` (L2) | + `QC_Flag`, `QC_Invalid` | + `QC_Flag`, `QC_Invalid` |
| `_process` (L2) | + abs_370…abs_950, abs_550, AAE, eBC | keeps the size bins only |
| `__call__` (L3) | invalid rows → NaN; both QC columns dropped | same |
| returned | BC, abs, AAE, eBC, metadata | dN/dlogDp matrix (statistics in `_stats.csv`, or appended with `include=('stats',)`) |

`_raw_reader` deliberately keeps *all* source columns so instrument metadata
(flow, temperature, RH, pressure, status) survives to L2; the readers that
narrow the frame do so in `_process`, never at L1.

---

## 2. QC machinery

### Rules and the builder

Every reader declares its checks as `QCRule`s and hands them to a
`QCFlagBuilder` (`core/qc.py`):

```
QCRule                          QCFlagBuilder
  name         "Invalid BC"       rules[]
  condition    df -> bool mask    add_rule() / add_rules()
  description  "0–20 000 ng/m³"   apply(df)   -> QC_Flag, QC_Invalid
  severity     'error'|'warning'  get_summary()
```

`apply` evaluates every rule as a vectorised mask, writes `QC_Flag = "Valid"` or
the comma-joined names of every rule that fired, and sets `QC_Invalid = True`
where at least one **error**-severity rule fired. A rule that raises is caught,
warned about, and treated as all-False. Nothing is NaN'd or dropped here —
masking is L3's job, on the verdict alone ([R2](#level-rules)).

`_process` may add further rules after derived columns exist (`Invalid AAE`
needs `AAE`), via `update_qc_flag`, which appends to an existing non-`Valid`
flag and raises the verdict if the new rule is invalidating.

The generic filters the rules are built from — `n_sigma`, `iqr`,
`time_aware_rolling_iqr`, `time_aware_std_QC`, `bidirectional_trend_std_QC`,
`spike_detection`, `isolated_spike_detection`, `hourly_completeness_QC`, `filter_error_status` — are
documented in the [QualityControl API](../api/QualityControl.md).

### Severity — not every flag is fatal

| Severity | Effect at L3 | Ships as |
|---|---|---|
| `error` (default) | row masked to NaN | every rule not listed below |
| `warning` (advisory) | flag recorded, measurement kept | `Insufficient` (every reader that has it), OCEC `Below MDL`, Xact `Upscale Warning`, Xact `High Uncertainty` |

The test is what the flag is *about*. `Insufficient` says an hour is thinly
covered — a statement about whether an **average** over that hour is
representative, not about whether the readings are real. A value below a
detection limit, or a vendor notice the instrument itself classes as a warning,
is a real measurement, and because masking is per row, invalidating it would
delete every other species at that timestamp too.

Reclassify per run without editing a reader:

```python
from AeroViz import RawDataReader, QC

# tighten an advisory flag back into an invalidating one
RawDataReader('SMPS', path, qc=QC(severity={'Insufficient': 'error'}))

# demote one — the closest thing to switching a check off
RawDataReader('AE33', path, qc=QC(severity={'Invalid AAE': 'warning'}))
```

Demoting does not stop the rule running: it still fires and still lands in
`QC_Flag`; the row just keeps its values. Nor does `qc=False`: on a fresh parse
`_QC` and `_process` run regardless and the L2 cache is written either way —
`qc=False` only changes what is *returned*, the parsed L1 frame with no masking,
no `outlier.json` and no report (`mean_freq` is still honoured).
A key naming no rule of the instrument being read raises `ValueError` listing
that instrument's flags, so a typo cannot silently do nothing.

### Lifecycle of one flag

```
_QC        QCRule.condition(df) → mask → QC_Flag    = "Below MDL, Status Error"
                                       → QC_Invalid = True   (Status Error is 'error';
                                                              Below MDL alone leaves it False)
_process   update_qc_flag(..., severity=...)        → "…, Invalid AAE"
log        "  Status Error: 24312 (4.9%)"  /  "  Below MDL: 1201 (2.4%) [advisory]"
report     yield counts rows that survived the verdict, so an advisory-only row counts
__call__   QC_Invalid → whole row NaN ; QC_Flag + QC_Invalid dropped
```

### The QC summary

As written to `{inst}.log` (the terminal shows the same numbers, sorted and
with zero-hit rules hidden — see [Terminal output](#terminal-output)):

```
AE33 QC Summary:
  Status Error: 24312 (4.9%)
  Invalid BC: 29265 (5.9%)
  Insufficient: 105481 (21.1%) [advisory]
  Invalid AAE: 25948 (5.2%)
  Valid: 356025 (71.2%)
  Usable: 461506 (92.3%)
```

`Valid` = passed every rule. `Usable` = no *invalidating* rule fired, i.e. what
survives into the output. They differ by exactly the rows carrying only advisory
flags. Rule counts overlap by design — a row can trip several.

Readers with a `_process` that reshapes the frame (AE33, AE43, BC1054, MA350,
SMPS, APS, Aurora, NEPH) store the summary in `_QC` and log it from `_process`
— the four aethalometers after adding `Invalid AAE`; TEOM, GRIMM, BAM1020,
OCEC, IGAC, Xact and EPA log it inside `_QC`. The same rows are also stamped into
`df.attrs['qc_rules']` as `{rule, count, percentage, severity, description}`,
so a consumer can explain an outage, not just measure it.

### Where a judgement is recorded

| Channel | Written by | Granularity | Content |
|---|---|---|---|
| `QC_Flag` column | `_QC` / `_process` (L2) | per row | `"Valid"`, or every rule that fired, advisory ones included |
| `QC_Invalid` column | `_QC` / `_process` (L2) | per row | boolean verdict — the only thing masking looks at |
| `_read_{inst}_qc.csv` | `_save_data` (L2) | per row | the flagged frame *before* masking — flag, verdict and value side by side |
| `{inst}.log` | all levels | per run | parse warnings, skipped/dropped files, mixed-resolution and stray-date warnings, QC summary, rates |
| `report.json` | `_generate_report` (L3) | per week / month + timeline | `rates.weekly` / `rates.monthly` (acquisition / yield / total), `timeline` of operational and down periods with reasons, `report_time` and `aeroviz_version` (when and by which AeroViz it was written) |
| `df.attrs` | `_stamp` (L3) | per call | provenance, `coverage_*` vs `requested_*`, `raw_freq`, rates, `qc_rules`, `status_conditions`; SMPS / APS also `size_dist_unit` (`'dN/dlogDp'`) and `source_units` (`{export unit: [files]}` for converted files) |
| terminal | `console_summary` (after the call) | per call | grouped summary of the above — see [Terminal output](#terminal-output) |

Both QC columns are dropped from the returned frame and from
`output_{inst}.csv`. To see the values behind a flag, write
`_read_{inst}_qc.csv` (`Output(files='all')`) or call with `qc=False`.

### Rates

All three are computed from the verdict on a 1 h resample; a period counts as
valid when at least 50 % of its points pass the verdict — the same line
`Insufficient` draws, so an hour it leaves unflagged also counts here (rows carrying only
advisory flags count as passing).

| Rate | Definition |
|---|---|
| Acquisition | periods with data / expected periods |
| Yield | periods passing QC / periods with data |
| Total | periods passing QC / expected periods |

`report.json` always carries a weekly (`W-MON`) and a monthly (`MS`) breakdown;
`QC(report_freq='W')` (or `'2MS'`, …) adds a per-period breakdown to the
**log**; the overall rates land in
`df.attrs['acquisition_rate' / 'yield_rate' / 'total_rate']`.
`process_timeline_report` adds up/down periods and matches them against a
`known_issues.yml` named by the `KNOWN_ISSUES_PATH` environment variable.

### Terminal output

With the console on (the default; `log=False` turns it off) the terminal shows a header and the progress
bar while the read runs, then **one summary** in fixed sections. Every message
still goes to `{inst}.log` as it happens; only the terminal copy is held back
and grouped.

```text
╭─ SMPS · TP_SMPS ──────────────────────╮
│  2026-03-01 00:00 → 2026-03-31 23:59  │
╰───────────────────────────────────────╯
✓ ━━━━━━━━━━━━━━━━━━━━━━━━━ 100% Reading SMPS files: 260331.TXT

Files       166 files · 162 used · 4 skipped
  ⚠ skipped 4 files on a different size-bin grid or scan range (read them alone with instrument_options={'size_range': ...})
      11.44–667.14 nm  2026-02-05_174800_SMPS.csv, …165400_SMPS.csv, …2026-02-06_174800_SMPS.csv
      13.6–478.3 nm    260213.TXT
Notes
  ⚠ Mixed time resolution across files (163× 6min, 2× 362s); using most common '6min'.

QC          all scans read (69,710)
  Valid                       984    1.4%  █
  Status Error             63,018   90.4%  ██████████████████
  Insufficient              5,920    8.5%  ██  advisory, data kept
  Invalid Number Conc         107    0.2%  █
  Usable                    6,665    9.6%  ██  valid + advisory only
  1 rule with no hits not shown

Coverage    2026/03/01 00:00 → 2026/03/31 23:54, hourly
  Acquisition 94.6%   Yield 0.6%   Total 0.5%
  03/01 ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░  03/31
  █ up 0 h · ░ down 743 h in 1 event
  longest gap:
    2026/03/01 00:00 → 2026/03/31 23:00  30 days 23 hours  Data Gap

Output      ⌘+click to open
  /Users/…/out
  output_smps.csv  95.0 KB
  report.json  2.6 KB
  SMPS.log  2.7 KB
  intermediate: _read_smps_qc.pkl  _read_smps_raw.pkl
```

| Section | Counts | Shows |
|---|---|---|
| **Files** | the files the pattern matched | used / excluded / skipped / converted, then one line per *kind* of problem with the first 3 files it concerns (`+N more (see log)`). Kinds: different size-bin grid, unit that cannot be converted, read errors, rows dropped, converted units, files on a non-default grid that were kept, files excluded by design (Xact calibration samples), files that held no data |
| **Notes** | — | any other warning or error, de-duplicated (first 5) |
| **QC** | all scans read, whatever the requested range | `Valid`, then only the rules that hit, sorted, with a bar; advisory rules marked *data kept*; `Usable` when it differs from `Valid` |
| **Coverage** | the requested period, hourly | the three [rates](#rates), the timeline bar, total up / down hours and the longest gaps (first 3; all of them are in `report.json`) |
| **Output** | the files this run wrote | each as a clickable link; unchanged `Output(split=...)` files are not listed |

The two scopes differ on purpose — QC describes the files, Coverage the period
asked for — so `Valid 1.4 %` and `up 0 h` above are not a contradiction: the
valid scans fall outside March.

Links are OSC 8 hyperlinks to `file://` URIs (spaces and CJK characters
percent-encoded), clickable in PyCharm, VS Code, iTerm2, WezTerm and Ghostty.
macOS Terminal.app clicks neither those nor a bare `file://` URI, so there the
section ends with a command to paste instead:
`open the folder: open '/Users/…/out'`. Other terminals show the paths as
plain text.

If the read raises, the Files and Notes gathered up to that point are still
printed before the exception, so a failure such as *All files were either
empty or failed to read* comes with the reason each file was skipped.

For reader authors: give a per-file message a group so the summary can fold
it — see [Contributing a Reader](contributing-reader.md#logging).

---

## 3. How a status judgement is made

Every status check goes through one function —
`QualityControl.filter_error_status` — in one of **four modes**. The mode
decides how the raw value is interpreted *and* how the `QC(ignored_status=)`
whitelist is applied.

| Mode | Raw value looks like | Error when | Instruments | `ignored_status` entries are… |
|---|---|---|---|---|
| `bitwise` | integer, OR-summed bits (`0`, `4`, `536870912`) | any non-whitelisted code in `ERROR_STATES` matches bitwise, or the value equals a `special_codes` entry | AE33, AE43, BC1054, MA350, **TEOM** | integer codes / bits **removed from the error definition** |
| `numeric` | flat integer code (`0`, `4`, `16`) | `status != ok_value` and not NaN | Aurora, NEPH | numeric codes **treated as OK** |
| `text` | free text, possibly comma-joined (`Normal Scan`, `Low aerosol flow,Neutralizer not active`) | any token is neither `ok_value` nor whitelisted | SMPS (six columns across two AIM dialects) | string tokens, matched **per token** |
| `binary_string` | space-grouped bit string (`0000 0000 0000 0000`) | any non-whitelisted bit remains set after clearing the whitelist mask | APS | integer bit masks **cleared before testing** |

Xact is the exception: its `ALARM` column is matched by **exact code** (errors
100–110, warnings 200–203), not through `filter_error_status`.

Two behaviours to know:

- **Empty means OK, always.** In `text` mode the sentinels `''`, `'nan'` and
  `'None'` are never errors. (`'None'` arrives when a column is missing from
  *some* files of a multi-file concat: pandas fills with `None`, which
  `astype(str)` renders as `'None'`.)
- **A missing status column reads as OK — but says so.** `filter_error_status`
  returns all-`False` for a column it cannot find, which is deliberate (mixed
  exports must not crash) but used to make a status rule *completely inert with
  no signal*. Every status reader now calls `check_status_columns` first and
  logs a warning naming what it looked for and what the file actually contains,
  so a new export dialect surfaces instead of silently passing every fault.

Entries that don't fit a reader's mode are skipped, so one whitelist can be
passed to any reader safely:

```python
from AeroViz import RawDataReader, QC

RawDataReader('TEOM',   path, qc=QC(ignored_status=[536870912]))          # bitwise: ignore "Dryer A"
RawDataReader('SMPS',   path, qc=QC(ignored_status=['Low aerosol flow'])) # text: per token
RawDataReader('APS',    path, qc=QC(ignored_status=[1, 2]))               # binary_string: clear bits 0,1
RawDataReader('Aurora', path, qc=QC(ignored_status=[4, 16]))              # numeric: extra OK codes
```

### Which condition, not just *a* condition

`Status Error` is a boolean verdict — it cannot say which bit tripped it. A
reader that declares `STATUS_BITS` (`{decimal: condition_name}`) gets the
register decoded into `df.attrs['status_conditions']` as
`{code, name, count, percentage}` per condition that actually fired, busiest
first, so a TEOM status of `8` is reported as *Ambient RH & Temp sensor* rather
than left as a number.

Where the manual packs several bits into one **field** (the aethalometers:
bits 1–0 are one of four operation states, 8–7 one of four tape states, 12–10
the running test), the reader declares `STATUS_FIELDS`
(`{field_mask: {field_value: (name, severity)}}`) instead and the whole field
value is matched — `3` is *Stopped*, `384` *Tape error*, `3072` *Change tape
procedure*. Those rows also carry `severity` (`error` / `warning` / `info`):
what QC does with the condition, so a consumer can pick the reason for a
`Status Error` from the `error` rows only.

| Reader | Column | Encoding | Named conditions |
|---|---|---|---|
| AE33 / AE43 | `Status` | `int`, fields | 23 states in 11 fields |
| BC1054 | `Status` | `int` | 12 |
| MA350 | `Status` | `int` | 14 |
| APS | `Status Flags` | `binary_string` | 9 |
| TEOM | `status` | `int` | 29 |
| Aurora / NEPH | `Status` / `status` | `numeric` | — flat codes, only `0` (OK) is defined |
| SMPS | six text columns | `text` | — free-text tokens, not codes |

Each of these six readers' API pages carries the full table under
`#### Status Condition Register`, and a test parses it back out and compares
it with `STATUS_BITS` / `STATUS_FIELDS`, so the documented table cannot drift from the code. `percentage` shares its denominator with `qc_rules` (the whole frame,
padding included); `count` is the absolute and the one to trust for a sparse
reader. `status_conditions` is **absent** from `df.attrs` where no table exists
(an incomplete map would read as "that condition never fired") or the status
column is missing, and `[]` where the register was clean. `qc_rules` is
likewise absent, not `None`, when `qc=False`.

---

## 4. `QC_Flag` vocabulary

Severity is `error` unless marked **advisory**.

| Flag | Meaning | Used by |
|---|---|---|
| `Valid` | passed every rule | all |
| `Status Error` | instrument status register reports a non-whitelisted condition | AE33, AE43, BC1054, MA350, SMPS, APS, Aurora, NEPH, TEOM |
| `Insufficient` | an hour holds < 50 % of the points it could have held, given how much of that hour the read covers — **advisory** | AE33, AE43, BC1054, MA350, SMPS, APS, Aurora, NEPH, TEOM, GRIMM |
| `Invalid BC` | any BC channel ≤ 0 or > 20 000 ng/m³ | AE33, AE43, BC1054, MA350 |
| `Invalid AAE` | AAE outside 0.7–3.0 (added in `_process`) | AE33, AE43, BC1054, MA350 |
| `Tape Error` | status code 384: tape not moving / end of tape — **advisory** | AE33, AE43 |
| `Invalid Number Conc` | total number concentration outside range (SMPS 10–1e6, APS 1–700 #/cm³; the SMPS bounds take `min_total_conc` / `max_total_conc` in `instrument_options` per run) | SMPS, APS |
| `CPC Over-range` | any bin's dN/dlogDp exceeds what the attached CPC is rated to count, given the recorded sheath ratio — inert (logged) when the file names no known detector model or has no flow columns | SMPS |
| `DMA Water Ingress` | any bin ≥ 400 nm exceeds 4 000 dN/dlogDp | SMPS |
| `Truncated Scan` | counts only below 2 × the smallest bin, every bin above exactly zero (DMA ramp never completed) | SMPS |
| `Impactor Cutoff` | AIM zeroed every bin above the impactor D50; those bins are NaN, the scan is kept — **advisory** | SMPS |
| `Event 4 High` | `Event 4` (time of flight out of range) > 100 in the scan | APS |
| `Invalid Scat Value` | any scattering channel ≤ 0 or > 2 000 Mm⁻¹ | Aurora, NEPH |
| `Invalid Scat Rel` | B < G < R — inverted wavelength dependence | Aurora, NEPH |
| `No Data` | every measurement channel NaN | Aurora, NEPH, GRIMM |
| `High Noise` | TEOM `noise` ≥ 0.01 | TEOM |
| `No Output` | `PM_NV` and `PM_Total` both exactly 0 (start-up, before the first concentration) | TEOM |
| `Held Step` | ≤ 12 records held between two spikes, ≥ 5 µg/m³ off the level on both sides — the instrument's averaging of one bad step | TEOM |
| `Below Hourly Limit` | the hour's mean `PM_Total` < −2 µg/m³ (`MIN_HOURLY_MC`; `instrument_options={'min_hourly_mc': ...}`) — whole hour | TEOM |
| `Hourly NV > Total` | the hour's mean `PM_NV` > mean `PM_Total` + 2 µg/m³ (`HOURLY_NV_TOLERANCE`) — whole hour | TEOM |
| `Spike` | change > 3 × median absolute change (taken as ≥ 5 µg/m³), or a large up-down reversal | TEOM |
| `Spike` | a single sample away from both neighbours by ≥ 2× and by > 5 (OC) or > 3 (EC) µgC/m³, or > 10 µg/m³ (BAM1020) | OCEC, BAM1020 |
| `Negative Conc` | any size channel is negative | GRIMM |
| `Invalid Conc` | PM ≤ 0 or > 500 µg/m³ | BAM1020 |
| `Invalid Carbon` | any carbon fraction ≤ −5 or > 100 µgC/m³ | OCEC |
| `Below MDL` | value at or below the method detection limit — **advisory** | OCEC |
| `Missing OC` | `Thermal_OC` or `Optical_OC` missing | OCEC |
| `Above MR` | concentration above the instrument's stated measurement range | IGAC |
| `Mass Closure` | Σ aerosol ions > PM2.5 | IGAC |
| `Missing Main` | any of NH₄⁺ / SO₄²⁻ / NO₃⁻ missing | IGAC |
| `Ion Balance` | cation/anion equivalent ratio outside 1.5 × IQR | IGAC |
| `Calibration Mode` | `SAMPLE_TYPE != 1` | Xact |
| `Instrument Error` | `ALARM` in 100–110 | Xact |
| `Upscale Warning` | `ALARM` in 200–203 — **advisory** (the instrument's own warning class) | Xact |
| `Short Sampling` | less than 30 minutes sampled in the hour (`MIN_SAMPLED_MINUTES`) | Xact |
| `Invalid Value` | element concentration outside 0–100 000 ng/m³ | Xact |
| `Internal Std Drift` | Nb outside ±20 % of its median | Xact |
| `High Uncertainty` | a normally-quantitative element reported above its detection limit with < 3σ confidence — **advisory** | Xact |
| `Negative` | any numeric column < 0 (air temperature excepted) | EPA |

---

## 5. Per-instrument reference

Each instrument has one page that is the single home for its raw format and
parse recipe, status column and error codes (with the decoded register table
where one exists), QC rules with severities, and output columns:

| Family | Pages |
|---|---|
| Aethalometers / BC | [AE33](../api/instruments/aethalometers/AE33.md) · [AE43](../api/instruments/aethalometers/AE43.md) · [BC1054](../api/instruments/aethalometers/BC1054.md) · [MA350](../api/instruments/aethalometers/MA350.md) |
| Particle sizers | [SMPS](../api/instruments/particle-sizers/SMPS.md) · [APS](../api/instruments/particle-sizers/APS.md) · [GRIMM](../api/instruments/particle-sizers/GRIMM.md) |
| Nephelometers | [Aurora](../api/instruments/nephelometers/Aurora.md) · [NEPH](../api/instruments/nephelometers/NEPH.md) |
| Mass | [TEOM](../api/instruments/mass/TEOM.md) · [BAM1020](../api/instruments/mass/BAM1020.md) |
| Chemistry | [OCEC](../api/instruments/chemical/OCEC.md) · [IGAC](../api/instruments/chemical/IGAC.md) · [Xact](../api/instruments/chemical/Xact.md) |
| External | [EPA](../api/instruments/other/EPA.md) |

The [Supported Instruments](../api/instruments/index.md) page carries the
catalogue and a rule-name table; §7 below is the one-line-per-instrument
matrix.

### Not readable through `RawDataReader`

#### Removed: VOC and Minion

Both were **pre-aggregated, second-hand data** — somebody else's processed
output, not an instrument's raw log — so there was no raw format for a reader to
parse and the readers only ran generic checks. They were withdrawn from
`RawDataReader` in v0.4.0; `RawDataReader('VOC', …)` / `('Minion', …)` raise a
`KeyError` carrying migration advice.

Read them yourself and go straight to the analysis functions:

```python
import pandas as pd
from AeroViz import voc_potentials

df = pd.read_csv('voc.csv', index_col=0, parse_dates=True,
                 na_values=('-', 'N.D.'))
df.columns = df.columns.str.strip()
out = voc_potentials(df)      # validates species against support_voc.json
```

Minion arrives as a monthly report spreadsheet (`read_excel`), with a units row
at the top and site-specific invalid markers (`維護校正`, `Nodata`, `0L`); the
handling depends on who produced that particular report, which is exactly why it
does not belong behind a general-purpose reader.

#### Q-ACSM — reader not implemented yet

A **real instrument**, but no reader exists: no sample export has been available
to write and test a parser against. It stays in `meta` (the 30-min native
frequency is known) and is registered in `supported_instruments.pending`, so
`RawDataReader('Q-ACSM', …)` raises a plain

```
NotImplementedError: Q-ACSM is a real instrument, but its reader is not
implemented yet — no sample export has been available to write and test a parser
against. Contribute one by adding AeroViz/rawDataReader/script/Q-ACSM.py with
_raw_reader and _QC ...
```

rather than an abstract-class `TypeError`. Removing the `pending` entry is all
that is needed once a reader lands.

---

## 6. Known limitations

Where the status/QC machinery is still doing less than it appears to:

| Instrument | Symptom | Status |
|---|---|---|
| **MA350** | `Status` column presence never verified against a real export | **open** — no fixture. `check_status_columns` will say so at runtime instead of passing everything |
| **GRIMM** | no concentration range check | **open by choice**: no sample corpus to calibrate one against, and a guessed threshold silently deletes good data |
| **SMPS `CPC Over-range`** | inert on files whose detector model is not in `CPC_MAX_CONC`, or that carry no flow columns | **open by design** — logged, and `instrument_options={'cpc_max_conc': ...}` enables it per run |
| **SMPS / APS counting efficiency** | the lowest SMPS channels and both APS ends under-count | **not corrected** — recorded in [Counting Efficiency](../theory/counting_efficiency.md) so the bias is known |
| **Aurora `S2`** | evidently a status bitfield, moves with the zero/span check | **not decoded** — no manual; kept as data |

---

## 7. Summary matrix

| Instrument | Pattern | Native | Status column | Mode | Rules | `_process` | Main outputs |
|---|---|---|---|---|:---:|:---:|---|
| [AE33](../api/instruments/aethalometers/AE33.md) | `…_AE33*.dat` | 1 min | `Status` | bitwise | 4 | ✅ | BC1–7, abs, AAE, eBC, Delta-C |
| [AE43](../api/instruments/aethalometers/AE43.md) | `…_AE43*.dat` | 1 min | `Status` | bitwise | 4 | ✅ | BC1–7, abs, AAE, eBC + metadata |
| [BC1054](../api/instruments/aethalometers/BC1054.md) | `*.csv` | 1 min | `Status` | bitwise | 4 | ✅ | BC1–10, abs, AAE, eBC + metadata |
| [MA350](../api/instruments/aethalometers/MA350.md) | `*.csv` | 1 min | `Status` (unverified) | bitwise | 4 | ✅ | BC1–5, abs, AAE, eBC + metadata |
| [Aurora](../api/instruments/nephelometers/Aurora.md) | `*.csv` | 1 min | `S1` (renamed to `Status`) | numeric | 5 | ✅ | sca_550, SAE + B/G/R, BB/BG/BR |
| [NEPH](../api/instruments/nephelometers/NEPH.md) | `*.dat` | 5 min | `status` (`Y` row f9) | numeric | 5 | ✅ | sca_550, SAE + B/G/R, BB/BG/BR |
| [SMPS](../api/instruments/particle-sizers/SMPS.md) | `*.txt`, `*.csv` | 6 min | 6 text columns (AIM 10.3 / 11.x) | text | 5 | ✅ | dN/dlogDp matrix (nm) |
| [APS](../api/instruments/particle-sizers/APS.md) | `*.txt` | 6 min | `Status Flags` | binary_string | 3 | ✅ | dN/dlogDp matrix (µm) |
| [GRIMM](../api/instruments/particle-sizers/GRIMM.md) | `*.dat` | 6 min | — | — | 3 | ❌ | size-channel concentrations |
| [TEOM](../api/instruments/mass/TEOM.md) | `*.csv` | 6 min | `status` | bitwise (32-bit) | 6 | ✅ | PM_Total, PM_NV, Volatile_Fraction |
| [BAM1020](../api/instruments/mass/BAM1020.md) | `*.csv` | 1 h | — | — | 2 | ❌ | Conc (µg/m³) |
| [OCEC](../api/instruments/chemical/OCEC.md) | `*LCRes.csv` | 1 h | — | — | 4 | ❌ | thermal / optical OC & EC, OC1–4, PC |
| [IGAC](../api/instruments/chemical/IGAC.md) | `*.csv` | 1 h | — | — | 4 | ❌ | up to 14 ion / gas species |
| [Xact](../api/instruments/chemical/Xact.md) | `*.csv` | 1 h | `ALARM` | exact code | 6 | ❌ | element concentrations + `_uncert` |
| [EPA](../api/instruments/other/EPA.md) | `*.csv` | 1 h | — | — | 1 | ❌ | air-quality reference data |
| Q-ACSM | `*.csv` | 30 min | — | — | *reader pending* | — | — |

`Rules` counts every `QCRule`, advisory ones and late ones (`Invalid AAE`)
included.

**Three registry categories** (`config/supported_instruments.py`):

- **supported** — every row above except Q-ACSM: a module in `script/` plus a
  `meta` entry.
- **pending** — `Q-ACSM`: a real instrument, reader not written yet →
  `NotImplementedError`.
- **removed** — `VOC`, `Minion`: pre-aggregated second-hand data, no raw log to
  parse → `KeyError` with migration advice, see
  [above](#removed-voc-and-minion).

---

## 8. Level rules (R1–R6) { #level-rules }

The contract behind the [four levels](data-levels.md). A change that breaks one of
these rules is a bug, not a preference.

**R1 — L1 keeps everything.**
`_raw_reader` returns *every* column in the source file, including instrument
metadata (flow, temperature, RH, pressure, status). Column selection is a L2
decision. Rationale: a column dropped at L1 is unrecoverable without a full
re-read of the raw archive.

**R2 — L2 judges but never destroys.**
QC writes its findings into `QC_Flag` (the record: every rule that fired) and its
verdict into `QC_Invalid` (boolean: did an *invalidating* rule fire). It does not
NaN, drop, or overwrite values. Masking is L3's job, and only L3's, and it masks
on the verdict — never on the mere presence of a flag. Rationale: rates
(`acquisition` / `yield` / `total`) are computed by comparing L1 against the L2
verdict — if L2 has already destroyed the values, the yield rate is unknowable,
and the user can never see *why* a point was rejected.

**R2a — a flag is invalidating only if the measurement is untrustworthy.**
A rule declares `severity='error'` (default) or `severity='warning'`. Advisory
flags are recorded and reported but keep their data. Rationale: a value below a
detection limit, or a vendor alarm the instrument itself classes as a *warning*,
is a real measurement — and because masking is per row, invalidating it deletes
every other species measured at that timestamp too. Per-run reclassification:
`RawDataReader(..., qc=QC(severity={'Insufficient': 'error'}))`.

The clearest test is to ask what the flag is *about*. `Insufficient` says an hour
is thinly covered — a statement about whether an **average over that hour** would
be representative, not about whether the readings in it are real. They are real,
so it is advisory. `Invalid BC` says the number itself is impossible; that one
invalidates.

*Classifying a new rule.* Default to `severity='error'`. Choose `'warning'`
only when the *value itself* is trustworthy and the flag describes a
circumstance around it. Two questions:

- *Would a careful analyst still use this number, given the flag?* If yes →
  advisory.
- *Does the flag describe this row's value, or its neighbours / its context?* A
  flag about context (hourly completeness, a nearby calibration) is a weak reason
  to delete a real measurement.

Advisory today: `Insufficient` (every reader that has it), OCEC `Below MDL`,
Xact `Upscale Warning` and `High Uncertainty`. `Spike` stays invalidating,
though arguably: it asserts the value is wrong, but the detector is a heuristic
that can catch real events — demote it per run with `QC(severity=...)` if your
analysis wants those points.

**R3 — native resolution is stored once; anything coarser is derived.**
L1/L2 are always at the frequency detected from the files
(`_resolved_freq`; `meta['freq']` is only a last-resort fallback). `mean_freq`
resampling happens at L3 only. Rationale: re-deriving 1 h from 1 min is cheap;
recovering 1 min from a stored 1 h average is impossible.

*Native means native.* The grid must match the instrument's actual period, not a
tidier number near it: on a grid that drifts against the data, every reading
edges closer to its neighbour's bin until two collide and one is dropped. A
115 s APS on a 2-minute grid loses ~3 % of a day this way. Where the grid cannot
be trusted, the loss is reported rather than absorbed.

**R4 — canonical is range-independent; presentation is range-dependent.**
The cache stores L1/L2 over the *files' own* coverage, never padded to a
requested range. Every range/padding/resampling decision is re-applied on each
call. Rationale: otherwise a cache written by `start='2024-01-01'` would silently
answer a later `start='2023-01-01'` call.

**R5 — derived quantities live at L2, not L1.**
Anything computed *from* measurements (absorption coefficients, Ångström
exponents, volatile fraction, size-distribution statistics) belongs in `_process`
or downstream (`AeroViz.size` / `optical` / `chemistry`), never inside
`_raw_reader`. Rationale: algorithms iterate; re-deriving from L1/L2 must not
require touching the raw archive.

**R6 — provenance is stamped once, at the end.**
`df.attrs` is written exactly once, in `_stamp`, after every transformation.
Rationale: `concat` drops conflicting `attrs`, so threading metadata through the
pipeline is unreliable — see `core/metadata.py`.

Where new code goes — reading the vendor's bytes (L1), judging quality (L2),
deriving a quantity (L2 `_process`, or outside the reader), shaping the answer
or writing a file (L3) — is spelled out, with the hook contract and the tests a
new reader needs, in [Contributing a Reader](contributing-reader.md).

---

## 9. Execution flow, step by step { #execution-flow }

What actually happens, in order, for `RawDataReader(inst, path, start=start, end=end, qc=True, mean_freq='1h')`.

### L1 — parse (`_read_raw_files`)

1. **Discover files** — glob every pattern in `meta[inst]['pattern']` (lower /
   upper / as-written), excluding the reader's own outputs.
2. **Parse each file** — `_raw_reader(file)`. A file that raises is logged as an
   error and skipped; a file that returns `None` / empty is logged at debug.
   If *every* file fails → `ValueError`.
3. **Detect the native frequency per file** — `detect_freq` (`inferred_freq`,
   else the median timestamp delta) *before* the merge. The median resolves to
   the nearest **second** once there are enough intervals to trust that
   precision (≥ 30), and to the nearest minute below that — an instrument whose
   period is not a whole number of minutes (the APS samples every 115 s) needs a
   grid that matches it.
4. **Resolve one grid frequency** — `resolve_freq`: the `raw_freq` instrument option >
   unanimous detection > most-common (sets `freq_mixed`, warns with the
   breakdown) > `meta['freq']`. A reader with `PIECEWISE_FREQ` (SMPS) then
   builds a frequency schedule from the per-file detections and keeps each
   period on its own grid — see
   [Frequency schedule](rawdatareader.md#frequency-schedule).
5. **Partition incompatible scan groups** — `_partition_compatible_scans`
   (no-op by default; SMPS reads every file on the 64-channel/decade lattice
   together and drops only a foreign grid or a narrower scan range, naming
   every dropped file in a warning).
6. **Merge** — files are taken in name order. Where several rows fall in one
   native time step, `_row_rank` may prefer some of them (TEOM: a row whose
   status is good; OCEC: the longest sample) and the others are dropped, with the count logged. What is
   left goes through `groupby(level=0).first()`: among equals the first file by
   name wins. Xact replaces this step (`_combine_rows`): it
   [averages the samples of an hour](../api/instruments/chemical/Xact.md#samples-to-hours).
7. **Flag stray timestamps** — `_flag_outlier_dates` (median/MAD, `k=10`).
   Warn by default; drop only with `QC(drop_outlier_dates=True)`.
8. **Snap to the native grid** — `_timeIndex_process` → `to_grid` → `snap_to_grid`:
   each row is *rounded* to its nearest bin (a push, so one reading can never be
   duplicated into two slots the way `reindex(method='nearest')` does). Rows that
   land in an already-occupied bin collapse, first wins — intended for genuine
   duplicates, but steady data loss when the grid does not match the true
   sampling period, so the count is **warned** with a pointer to `raw_freq`.
9. **Coerce to numeric**, preserving columns that are genuinely textual (a
   status column that coerces entirely to NaN is kept as text).

→ **L1 frame.**

### L2 — quality control and derivation

10. **`_QC(raw.copy())`** — the reader builds `QCRule`s into a `QCFlagBuilder`;
    `apply` evaluates every rule as a vectorised mask, writes
    `QC_Flag = "Valid"` or a comma-joined list of the rules that fired, and sets
    `QC_Invalid` where at least one *invalidating* rule fired. A rule that raises
    is caught, warned, and treated as all-False. `get_summary` is stored on the
    reader for logging and reports both `Valid` (passed everything) and `Usable`
    (nothing invalidating).
11. **`_process(qc)`** — derived quantities; may add more flags via
    `update_qc_flag` (which appends to an existing non-`Valid` flag). Readers
    without derived quantities inherit the identity default and log the summary
    inside `_QC` instead.
12. **`_save_data`** — write `_read_*_raw.{pkl,csv}` and `_read_*_qc.{pkl,csv}`,
    stamped with `cache_format` and the parse provenance (`n_files`, `raw_freq`,
    `freq_mixed`, `freq_schedule`).

→ **L2 frame.** Everything up to here is skipped entirely on a whole-frame
cache hit. With `Cache(mode='incremental', dir=...)` there is a finer cache
one level down: step 1 loads each *unchanged* file's parsed frame instead of
parsing it, and steps 2–12 run as usual (see [§10](#caching-semantics)). Step 1 can also run on
several threads (`Cache(workers=...)`); files are merged in name order regardless,
so neither option changes the frame.

### L3 — presentation (every call, cache hit or not)

13. **Place on the requested range** — `_timeIndex_process(start, end)`;
    `fill_missing=True` pads out to `[start, end]`, `False` clamps to the data's
    coverage.
14. **Apply `outlier.json`** — `_outlier_process` NaNs operator-declared
    intervals found in `{path}/outlier.json` plus any `outliers` windows from
    the QC config or `QC(outliers=)` (**qc path only**).
15. **Apply the verdict** — rows where `QC_Invalid` → all columns NaN; both
    `QC_Flag` and `QC_Invalid` dropped from the public frame. A frame with no
    verdict column (a hand-built one, or a pre-severity cache) falls back to
    "any flag invalidates".
16. **Report** — `_generate_report` computes acquisition / yield / total rates
    from L1-vs-flag on a 1 h resample, per `QC(report_freq=)` period (`'W'`, `'MS'`, …) and
    overall; `process_timeline_report` adds up/down periods and matches them
    against `known_issues.yml` (path from `KNOWN_ISSUES_PATH`).
17. **Resample** — `resample(mean_freq).mean().round(4)` *only* if `mean_freq`
    was given; otherwise the native grid is returned.
18. **Write outputs** — the main CSV (`output_{inst}.csv`; `_dNdlogDp.csv` for
    SMPS/APS) and `report.json`; SMPS/APS additionally write `_stats` (and
    `_dSdlogDp` / `_dVdlogDp` when asked for) via `finalize_size_dist`.
19. **Stamp** — `_stamp` writes `df.attrs` (provenance, coverage, requested
    range, native freq, rates, and `qc_rules`) and removes the internal
    `cache_format` marker.

    `qc_rules` is the QC summary as JSON-ready rows —
    `{rule, count, percentage, severity, description}` per rule, plus the
    `Valid` and `Usable` totals. The rates say *how much* was lost, these say
    *which rule* lost it, which is the difference between a consumer being able
    to report an outage and being able to explain one. Captured from whatever
    `log_qc_summary` was last handed, so readers that add a rule in `_process`
    (via `extend_qc_summary`) contribute their rule too. Absent from `df.attrs` when `qc=False`.

    `status_conditions` goes one level further for readers with a bitwise
    status register and a transcribed `STATUS_BITS` / `STATUS_FIELDS` table (AE33, AE43, BC1054,
    MA350, APS, TEOM):
    `{code, name, count, percentage}` per condition that actually fired,
    busiest first. `Status Error` can only report that *a* bit was set — the QC
    verdict is a boolean, so the identity of the bit is gone the moment it is
    computed. This is what makes a status of `8` legible as
    *Ambient RH & Temp sensor*. Absent from `df.attrs` where no table exists (an
    incomplete map would read as "that condition never fired") or the status
    column is missing; `[]` where the register was clean.

---

## 10. Caching semantics { #caching-semantics }

| | L1 / L2 (canonical) | L3 (presentation) |
|---|---|---|
| Stored | `_read_*_raw.pkl`, `_read_*_qc.pkl` | never |
| Keyed by | instrument + folder | — |
| Depends on `start`/`end`/`mean_freq`/`fill_missing` | **no** | yes |
| Invalidated by | `cache='rebuild'`, `cache_format` mismatch | — |
| Extended by | `cache='append'` (parses new files, concats, re-saves); `Cache(mode='incremental', dir=...)` (per-file cache, see below) | — |

`CACHE_FORMAT = 10` is stamped into `df.attrs['cache_format']`; a pickle written
by an older layout is detected as stale and re-parsed automatically (9: the QC
summary is cached alongside the frame, so `df.attrs['qc_rules']` survives a
cache hit; 10: the EPA `Negative` rule no longer covers air temperature, so
flags cached before that are redone). Parse provenance (`n_files`, `raw_freq`, `freq_mixed`, and each
file's export unit for `df.attrs['source_units']`) round-trips through the
pickle so a cache hit still reports it in `df.attrs`.

**Per-file parse cache** (`core/parse_cache.py`, opt-in with `Cache(mode='incremental', dir=...)`).
Below the whole-frame pkl sits a cache of each raw file's L1 parse — one pickle
per file under `{dir}/{INSTRUMENT}/{source-folder hash}/`, keyed by file
name, size, mtime, reader, AeroViz version, `PARSE_CACHE_FORMAT` (now 4: SMPS
metadata renamed to the AIM 10.3 names, unit conversion, per-file
`export_unit` tag) and a reader salt (`_parse_cache_salt`). `Cache(mode='incremental')` bypasses the whole-frame pkl,
reuses every unchanged file and parses the rest; stale entries are pruned;
`Cache(mode='rebuild', dir=...)` rebuilds it. Readers whose `_raw_reader` keeps side state (SMPS:
the CPC detector fields) carry it in the cached frame's `attrs['parse_meta']`
via `_collect_parse_meta` / `_apply_parse_meta`. The entries are pickles —
keep `Cache(dir=...)` on a local disk nobody else writes to.
