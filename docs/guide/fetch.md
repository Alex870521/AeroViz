# Lab data API: `AeroViz.fetch`

Data from the AeroViz website straight into a pandas DataFrame — the lab's own
stations (hourly values and size distributions) and outside networks such as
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

ds = client.dataset("timeseries")         # the lab's hourly data
ds.describe()                             # its parameters, with choices and defaults
ds.stations()                             # its lookups, named by the website
ds.variables("NZ", "BC1054")              # names, units, wavelengths, data period, usage notes

df = ds.get(station="FS", instrument="AE33", variables=["bc_880nm", "ebc"],
            start="2025-01-01", end="2025-12-31")

# the same in one line
df = client.get("timeseries", station="FS", instrument="AE33", variables=["bc_880nm", "ebc"],
                start="2025-01-01", end="2025-12-31")
```

| Item | Meaning |
|---|---|
| Parameters | As listed by `describe()`; a list (e.g. `variables`) is sent comma-separated; omit an optional one for its default |
| `start`, `end` | `YYYY-MM-DD` strings or dates, Taipei time; **`end` is inclusive** |
| Index | `time`, Asia/Taipei; what the timestamp means is in `attrs["time_label"]` (usually the **start** of the hour) |
| Missing | `NaN` |
| Long ranges | Fetched in pieces of the size the website allows for that dataset, and joined |
| Rate limits | On HTTP 429 it waits as the server asks and retries, up to 3 times |
| `attrs` | `dataset`, the request's context (station, instrument, site, …), `units`, `time_label`, `notes` |

Unknown parameters, a missing required one or a value outside its choices raise before any
request is sent. pandas does not always keep `attrs` through merges; save them first if needed.

## Datasets

What the website lists today:

| Dataset | Parameters | What it is |
|---|---|---|
| `timeseries` | `station`, `instrument`, `variables` | The lab's hourly values, one column per variable. Names are the same across instruments for the same quantity — `bc_880nm` is `BC6` on an AE33 and `BC9` on a BC1054 |
| `psd` | `station`, `instrument` (`SMPS`/`APS`), `resolution` (`1hr`/`6min`) | Size distributions, dN/dlogDp (#/cm³): one column per diameter, as numbers (`df.columns.name` is `diameter_nm` or `diameter_µm`). `1hr` covers the standard window; `6min` is the stored scans. Only times with a measurement have a row; which stations have one is in `stations()["distributions"]` |
| `epa` | `site` (Chinese name, e.g. `鳳山`), `variables` | Ministry of Environment air-quality stations; MOENV's published values, which MOENV may revise |
| `codis` | `site` (CWA station ID, e.g. `467441`), `variables` | Central Weather Administration stations, from 2026, including the automatic visibility (km) |
| `era5` | `points` (`"lat,lon;lat,lon"`, up to 20), `variables` | ERA5 single-level reanalysis at the nearest 0.25° cell; long format, one row per (time, point) |

```python
sizes = client.get("psd", station="FS", instrument="SMPS", start="2025-11-01", end="2025-11-30")
met = client.get("codis", site="467441", variables=["visibility", "relative_humidity"],
                 start="2026-01-01", end="2026-06-30")
```

`client.datasets()` is always the current list; `client.dataset(name).describe()` the current parameters.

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
| `BadRequest` | Unknown station, site, instrument or variable — the message lists the valid ones |
| `RateLimited` | Still over a rate limit after retrying |
| `ConnectionFailed` | Server unreachable or timed out |
| `ServerError` | The server failed; report it to an administrator |

Missing settings, an unknown dataset, bad parameters and malformed dates raise
`ValueError` / `TypeError` before any request is sent.
