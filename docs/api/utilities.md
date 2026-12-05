# Utilities

Three small helpers, importable from `AeroViz`: two loaders for the demo data
the examples run on, and `group_stats` for the "mean per state / season / bin"
tables several plots take.

## Demo data

```python
from AeroViz import load_demo, load_demo_psd

df = load_demo()          # hourly chemistry, optics, gases and meteorology
psd = load_demo_psd()     # hourly particle number size distribution, dN/dlogDp
```

Both return a pandas DataFrame indexed by time, 2021-02-01 to 2021-03-31
(1416 rows). The columns of `load_demo_psd()` are diameters in nm, 11.8 to
2437.

For your own files use the [readers](RawDataReader/index.md), or
`pandas.read_csv(path, index_col=0, parse_dates=True)` for a table that is
already tidy.

## `group_stats`

```python
from AeroViz import group_stats, load_demo

df = load_demo()

mean, std = group_stats(df, 'State')                      # Clean / Transition / Event
mean, std = group_stats(df, 'Season')                     # DJF / MAM / JJA / SON
mean, std = group_stats(df, 'WS', bins=[0, 2, 4, 6, 10])  # fixed bin edges
mean, std = group_stats(df, 'PM2.5', quantiles=4, labels=['Q1', 'Q2', 'Q3', 'Q4'])
```

It returns **two DataFrames**, the mean and the standard deviation of every
numeric column: one row per group, then a `Total` row over the whole frame.
The frame you pass in is not modified.

`by` is a column name, or one of five groupings that are worked out for you:

| `by` | Groups | Decided from |
|---|---|---|
| `'Hour'` | 0 to 23 | the time index |
| `'Diurnal'` | `Day` (07:00 to 18:59), `Night` | the time index |
| `'Season'` | `DJF`, `MAM`, `JJA`, `SON` | the month, or your own periods (`seasons=`) |
| `'State'` | `Clean`, `Transition`, `Event` | two quantiles of `state_column` over the whole record |
| `'Season_State'` | `Clean`, `Transition`, `Event` | the same quantiles, taken within each season |

A column of the same name in your frame takes precedence over the built-in.

**Summarising a few columns only.** Pass the columns to summarise as `df` and
the full frame as `support`; the grouping is looked up, or worked out, there:

```python
mean, std = group_stats(df[['AS', 'AN', 'EC']], 'State', support=df)
```

**Pollution state.** By default a row is `Clean` below the 20th percentile of
`Extinction`, `Event` at or above the 80th, and `Transition` in between. Both
can be changed, and a row with no value in that column belongs to no state:

```python
mean, std = group_stats(df, 'State', state_column='PM2.5', state_bounds=(0.25, 0.75))
```

**Your own seasons.** Give each a name and its first and last timestamp (both
included). Rows that fall in none of them are left out of the groups:

```python
campaign = {'Winter': ('2020-12-30', '2021-03-25 23:00'),
            'Spring': ('2021-03-26', '2021-05-06 23:00')}
mean, std = group_stats(df, 'Season', seasons=campaign)
```

## Renamed in 0.7.0

`DataBase` and `DataClassifier` still work and emit a `DeprecationWarning`;
they are removed in 0.8.0.

| Before | Now |
|---|---|
| `DataBase(load_data=True)` | `load_demo()` |
| `DataBase(load_PSD=True)` | `load_demo_psd()` |
| `DataBase(path)` | `pandas.read_csv(path, index_col=0, parse_dates=True)` |
| `DataClassifier(df, by='State', df_support=full)` | `group_stats(df, 'State', support=full)` |
| `DataClassifier(df, by='WS', cut_bins=edges)` | `group_stats(df, 'WS', bins=edges)` |
| `DataClassifier(df, by='PM2.5', qcut=4)` | `group_stats(df, 'PM2.5', quantiles=4)` |

Three results differ from before, each because the old one was wrong or tied
to one dataset:

- `'Season'` goes by month in `group_stats`. `DataClassifier` keeps the four
  fixed periods of 2020 to 2021 it had built in; pass them as `seasons=` to
  keep them under the new name.
- `'Season_State'` now uses each season's own quantiles. Before, the last
  season's were applied to every row.
- A row with no `Extinction` used to be counted as `Transition`; it is now in
  no state. With bin edges of unequal width, the default group names are the
  true bin centres.

## API

::: AeroViz.tools.load_demo

::: AeroViz.tools.load_demo_psd

::: AeroViz.tools.group_stats
