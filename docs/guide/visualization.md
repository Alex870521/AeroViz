# Visualization Tutorial

AeroViz provides rich visualization tools for aerosol data analysis and publication.

The matplotlib functions return `(fig, ax)` and don't call `plt.show()` —
notebooks display the figure; in a script call `plt.show()` or pass
`show=True`. `timeseries_interactive` returns a Plotly figure. `scatter`, `box`, `timeseries` and `diurnal_pattern` take a
time-indexed `DataFrame`; `bar`, `violin` and `pie` take pre-aggregated inputs
(described with each function).

## Basic Usage

The examples use the bundled demo dataset; swap in your own time-indexed frame.

```python
from AeroViz import plot, DataBase

data = DataBase(load_data=True)   # hourly demo data: PM2.5, BC, NO2, O3, RH, WS, WD, ...

# Scatter plot (x / y are column names)
plot.scatter(data, x='BC', y='PM2.5')

# Time series (y is the column, or list of columns, to plot)
plot.timeseries(data, y='BC')
```

---

## Basic Charts

### Scatter Plot

```python
from AeroViz.plot import scatter

# Basic scatter plot
scatter(data, x='BC', y='PM2.5')

# With regression line
scatter(data, x='BC', y='PM2.5', regression=True)

# Color mapping
scatter(data, x='BC', y='PM2.5', c='RH', cmap='viridis')
```

![Scatter coloured by a third column and sized by a fourth](../assets/scatter.png)

### Regression Analysis

```python
from AeroViz.plot import linear_regression, multiple_linear_regression

# Linear regression (x, y are column names or lists of columns)
linear_regression(data, x='BC', y='PM2.5')

# Multiple linear regression (several predictors)
multiple_linear_regression(data, x=['BC', 'NO2', 'O3'], y='PM2.5')
```

### Box Plot

`box(df, x, y, x_bins=None)` draws `y` grouped by `x`, choosing one of two
modes automatically:

- **Categorical** — `x` is non-numeric (a `'season'` label, say) or `x_bins`
  is omitted: one box per unique value of `x`.
- **Binned** — `x` is numeric and `x_bins` is given: `x` is cut at those edges
  (integer or float, any width, no rounding) and one box is drawn per bin.

```python
import numpy as np
from AeroViz.plot import box

# Categorical: one box per season label
data['season'] = (data.index.month % 12 // 3).map({0: 'DJF', 1: 'MAM', 2: 'JJA', 3: 'SON'})
box(data, x='season', y='PM2.5')

# Binned: PM2.5 by wind-speed bins (0-2, 2-4, ... m/s)
box(data, x='WS', y='PM2.5', x_bins=np.arange(0, 11, 2))

# Binned with float edges
box(data, x='RH', y='PM2.5', x_bins=[0, 42.5, 65, 80, 100])
```

> `violin` is the alternative when your data is already *wide* — one column per
> category (see below).

### Bar Chart

`bar(data_set, data_std, labels, unit, ...)` — `data_set` is a DataFrame indexed
by component name, with one column per group; `data_std` is the matching error
DataFrame (or `None`).

```python
import pandas as pd
from AeroViz.plot import bar

# Component contributions
components = ['AS', 'AN', 'OM', 'EC', 'Soil', 'SS']
data_set = pd.DataFrame({'PM2.5': data[components].mean()})  # index = components
bar(data_set, None, components, 'ug/m3')
```

### Violin Plot

`violin(df, unit, ...)` — `df` is wide, with one column per category and each
column holding that category's observations.

```python
from AeroViz.plot import violin

# Distribution comparison, one column per category
violin(data[['PM1', 'PM2.5', 'PM10']], 'µg/m3')
```

### Pie Chart

`pie(data_set, labels, unit, style, ...)` — `data_set` is a dict `{group: values}`
(or a DataFrame), `style` is `'pie'` or `'donut'`.

```python
from AeroViz.plot import pie

# Component proportions. The unit string is rendered as a mathtext label, so
# avoid a bare '%' (it fails to render) — use 'percent' or an escaped r'\%'.
pie({'PM2.5': data[components].mean().tolist()}, components, 'percent', 'donut')
```

---

## Time Analysis Charts

### Time Series

```python
# Single variable
plot.timeseries(data, y='BC')

# Multiple variables on the primary axis
plot.timeseries(data, y=['BC', 'PM2.5', 'PM10'])

# Quick interactive Plotly view (one trace per column; toggle via legend)
plot.timeseries_interactive(data, columns=['BC', 'PM2.5'])
```

### Diurnal Variation

```python
# Single variable diurnal pattern (mean +/- spread by hour of day)
plot.diurnal_pattern(data, y='BC')

# One column per call; pass ax= to draw another onto the same axis
fig, ax = plot.diurnal_pattern(data, y='PM2.5')
```

---

## Advanced Charts

### Size-distribution heatmap

```python
# Time × diameter heatmap of a dN/dlogDp matrix (index = time, columns = diameters),
# e.g. RawDataReader('SMPS', ...) output; the demo has one too:
df_pnsd = DataBase(load_PSD=True)
plot.distribution.psd_timeseries(df_pnsd, unit='Number')   # 'Surface' | 'Volume' | 'Extinction'
```

### Log-probability plot

```python
# Cumulative fraction on a probit axis vs. log diameter: a lognormal mode is a
# straight line. The legend gives the median (CMD / SMD / VMD) and
# GSD = D84.13 / D50; rows of a matrix are averaged first.
plot.distribution.log_probability(df_pnsd, weighting='volume')

# The numbers behind it
cum = plot.distribution.cumulative_fraction(df_pnsd, weighting='number')
```

Any axis can use the scale on its own: `ax.set_xscale('probability')`.

### Event evolution

```python
# One episode: extinction (left) and ventilation coefficient (right), day vs.
# night points, on a background shaded by PM2.5
event = data.loc['2021-02-01':'2021-02-07']
fig, ax = plot.event_evolution(event, y='Extinction', y2='VC', shade='PM2.5')
ax.right_ax   # the VC axis
```

### Chemical enhancement by pollution state

```python
from AeroViz.tools import DataClassifier

# Mean ± std per state (Clean / Transition / Event); the label over each bar is
# its ratio to the previous state. ALWC goes on a right axis by default.
species = ['AS', 'AN', 'POC', 'SOC', 'Soil', 'SS', 'EC', 'ALWC']
mean, std = DataClassifier(data[species], by='State', df_support=data)
plot.chemical_enhancement(mean, std)
```

### Extinction contour

```python
# Koschmieder-style fit: extinction as a power law of PM2.5 × gRH,
# drawn as a contour over the PM2.5 / gRH plane.
# Needs the columns 'PM2.5', 'gRH' and 'Extinction' (all in the demo data).
plot.contour(data[['PM2.5', 'gRH', 'Extinction']])
```

### Wind Rose

```python
# wind_rose lives in the meteorology submodule; WS / WD are column names
# Wind-frequency rose (binned by speed)
plot.meteorology.wind_rose(data, WS='WS', WD='WD', typ='bar')

# Scatter rose coloured by a pollutant (the default typ='scatter' needs val=)
plot.meteorology.wind_rose(data, WS='WS', WD='WD', val='BC')

# Conditional bivariate probability function (pollutant by wind sector/speed)
plot.meteorology.CBPF(data, WS='WS', WD='WD', val='BC')
```

![Wind rose and CBPF](../assets/windrose_CBPF.png)

### Correlation Matrix

```python
# Correlation heatmap
cols = ['BC', 'PM2.5', 'PM10', 'NO2', 'O3']
plot.corr_matrix(data[cols])
```

![Correlation matrix with significance stars](../assets/corr_matrix.png)

---

## Styling and saving

Drawing into your own axes, multi-panel layouts, fonts, colour-blind-safe
palettes, journal column widths and `savefig` settings are collected in
[Publication Figures](publication-figures.md).

## Related Topics

- [Plot API Reference](../api/plot/index.md) · [Publication Figures](publication-figures.md)
- [Size Distribution](size_distribution.md) · [Optical Closure](optical_closure.md) · [Chemical Analysis](chemical_analysis.md) · [VOC Analysis](voc_analysis.md)
