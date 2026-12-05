# Lab data API: `AeroViz.fetch`

Data from the AeroViz website straight into a pandas DataFrame — the lab's own
stations (values and size distributions, hourly, native or averaged to your interval) and outside networks such as
MOENV and CWA — with no raw files and no reader. It is for members
of the lab only: every request needs a personal key, and a key works only while
its holder has the **Data API** permission.

`AeroViz.fetch` only fetches. It does not read raw files, analyse, plot or
write anything back. It is not imported by `import AeroViz`; import it
explicitly.

## Get a key

1. On the website, open **Data Center → Data API** and apply for access.
2. Once an administrator approves it, create a key on the same page. The key is
   shown **once** — copy it then. Keys expire; create a new one when it does.
3. Keep it in environment variables, never in code or in git:

```bash
export AEROVIZ_API_KEY="<your key>"
export AEROVIZ_API_URL="<website address>"
```

`AEROVIZ_API_URL` is the website's root address (the Data API page shows it), with no path. Both can also
be passed to `Client(api_key=..., base_url=...)`.

## Use

The website publishes a **catalog** of what can be fetched. The client follows it, so a
dataset, parameter or limit the website adds or changes works without upgrading this package.

```python
from AeroViz.fetch import Client

client = Client()
client.datasets()                         # every dataset: title, required parameters, lookups

ds = client.dataset("supersite")          # the lab's own stations
ds.describe()                             # its parameters, with choices and defaults
ds.stations()                             # its lookups, named by the website
ds.variables("NZ", "BC1054")              # names, units, wavelengths, data period, usage notes

df = ds.get(station="FS", instrument="AE33", variables=["bc_880nm", "ebc"],
            start="2025-01-01", end="2025-12-31")

# the same in one line
df = client.get("supersite", station="FS", instrument="AE33", variables=["bc_880nm", "ebc"],
                start="2025-01-01", end="2025-12-31")
```

| Item | Meaning |
|---|---|
| Parameters | As listed by `describe()`; a list (e.g. `variables`) is sent comma-separated; omit an optional one for its default |
| `start`, `end` | `YYYY-MM-DD` strings or dates, Taipei time; **`end` is inclusive** |
| Index | `time`, Asia/Taipei; what the timestamp means is in `attrs["time_label"]` (usually the **start** of the hour or interval) |
| Missing | `NaN` |
| Long ranges | Fetched in pieces of the size the website allows for that dataset, and joined |
| Rate limits | On HTTP 429 it waits as the server asks and retries, up to 3 times |
| Cache | Data is kept on disk for a week, so running a script again does not fetch it again; see [Cache](#cache) |
| `attrs` | `dataset`, the request's context (station, instrument, site, …), `units`, `time_label`, `notes` |

Unknown parameters, a missing required one or a value outside its choices raise before any
request is sent. pandas does not always keep `attrs` through merges; save them first if needed.

## Cache

Each piece of data `get()` fetches is saved on disk, gzipped, and used for **one week**: running
the same script again reads it from there instead of fetching it again. After a week it is fetched
again. If the website re-imports or re-checks data you already have, call
`client.clear_cache()` to get it at once rather than within the week.

- Requests whose `end` is within the **last 7 days** are never cached: that data is still arriving.
  In a long range only the pieces that end that recently are fetched again.
- The catalog and lookups (`datasets()`, `stations()`, `variables()`, …) are not cached.
- The folder is `AEROVIZ_CACHE_DIR` if set, else `$XDG_CACHE_HOME/aeroviz/fetch`, else
  `~/.cache/aeroviz/fetch`; only you can read it. The API key is not stored.

```python
client = Client(cache=False)            # always fetch
client = Client(cache="/scratch/aeroviz")   # another folder
client.clear_cache()                    # delete what is cached; returns how many entries
```

## Datasets

What the website lists today:

| Dataset | Parameters | What it is |
|---|---|---|
| `supersite` | `station`, `instrument`, `variables`, `resolution` | The lab's own stations, one column per variable. Names are the same across instruments for the same quantity — `bc_880nm` is `BC6` on an AE33 and `BC9` on a BC1054. `variables="distribution"` on an SMPS or APS gives the size distribution instead (see below) |
| `epa` | `site` (Chinese name, e.g. `鳳山`), `variables` | Ministry of Environment air-quality stations; MOENV's published values, which MOENV may revise |
| `codis` | `site` (CWA station ID, e.g. `467441`), `variables` | Central Weather Administration stations, from 2026, including the automatic visibility (km) |
| `era5` | `points` (`"lat,lon;lat,lon"`, up to 20), `variables` | ERA5 single-level reanalysis at the nearest 0.25° cell; long format, one row per (time, point) |

```python
met = client.get("codis", site="467441", variables=["visibility", "relative_humidity"],
                 start="2026-01-01", end="2026-06-30")
```

`client.datasets()` is always the current list; `client.dataset(name).describe()` the current parameters.

### Resolution and size distributions (`supersite`)

`resolution` is `1h` by default. `native` is what the database stores; `10min`, `30min`, `3h`, `1d` … are
averages over that interval, aligned to Taipei midnight.

- Only SMPS and APS size distributions are stored finer than an hour (6-minute scans; 5-minute on the FS
  SMPS from 2026-11-20). Every other instrument was averaged to hours on import, so its `native` is `1h`
  and it cannot go below `1h`.
- An interval must divide a day evenly and cannot be finer than the data. For longer averages, resample in pandas.
- An interval gets a value only when at least 75 % of its expected samples are there; otherwise `NaN`.
- Ratios and shape parameters (`aae`, `sae`, `gmd_*`, `gsd_*`, …) averaged over more than an hour are the
  mean of the hourly values, not recomputed — a `DataNote` says so.

`variables="distribution"` gives dN/dlogDp (#/cm³), one column per diameter as numbers
(`df.columns.name` is `diameter_nm` or `diameter_µm`). It must be asked for on its own. `native` returns every
stored bin; averaged resolutions return the standard window (SMPS 11.8–593.5 nm), comparable across the
2026-11-20 instrument change. Only times with a measurement have a row. Which stations have one:
`stations()["distributions"]`, and `variables(station, "SMPS")` lists `distribution` with its data period.

```python
daily = client.get("supersite", station="FS", instrument="AE33", variables="bc_880nm", resolution="1d",
                   start="2025-01-01", end="2025-12-31")
scans = client.get("supersite", station="FS", instrument="SMPS", variables="distribution",
                   resolution="native", start="2025-11-01", end="2025-11-30")
```

## Usage notes

Some stations, instruments and periods have known problems. When the data you
fetch overlaps one, a `DataNote` warning is raised — **read it before
analysing**. Once checked:

```python
import warnings
from AeroViz.fetch import DataNote

warnings.filterwarnings("ignore", category=DataNote)
```

## Errors

All inherit from `FetchError`; `status_code` holds the HTTP status (None when no
response arrived). The message is the server's own explanation.

| Exception | Cause |
|---|---|
| `AuthError` | Key invalid, expired or revoked; no Data API permission; account disabled |
| `BadRequest` | Unknown station, site, instrument or variable, or a resolution the data cannot give — the message lists the valid ones |
| `RateLimited` | Still over a rate limit after retrying |
| `ConnectionFailed` | Server unreachable or timed out |
| `ServerError` | The server failed; report it to an administrator |

Missing settings, an unknown dataset, bad parameters and malformed dates raise
`ValueError` / `TypeError` before any request is sent.
