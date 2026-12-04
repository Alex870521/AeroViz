# Publication Figures

General matplotlib practice for turning an AeroViz plot into a journal figure.
Every plot function returns `(fig, ax)` and draws into axes you pass with
`ax=`, so the usual matplotlib workflow applies.

## What a plot function does (and doesn't) do to matplotlib

- **Its own figure, its own style.** Without `ax=` / `fig=`, the function makes
  a new figure in the AeroViz style (serif font, bold labels, 600 dpi). The
  style is applied only to that figure: your `plt.rcParams` are unchanged
  afterwards, and `fig.savefig(...)` of that figure saves at 600 dpi, transparent,
  with a tight bounding box.
- **Your axes, your style.** With `ax=` (or `fig=`), it draws into your figure
  and applies no style of its own, so the panels match your `rcParams` /
  `plt.style.use(...)`.
- **Nothing is shown for you.** Functions no longer call `plt.show()`, so you
  can keep editing `fig` / `ax` after the call. Notebooks display the figure
  automatically; in a script, call `plt.show()` yourself or pass `show=True`.
- **Multi-panel templates take `fig=`.** `optical.mie_contribution`,
  `optical.imaginary_index_effect`, `optical.refractive_index_map` and
  `timeseries_template` lay out several panels themselves; give them a figure
  or a `fig.subfigures(...)` slot to fill.
- **Polar / 3-D / map axes.** `meteorology.wind_rose` needs a `'windrose'`
  axes (`import windrose`), `optical.scattering_phase` a `'polar'` one,
  `optical.response_surface` a `'3d'` one, `radar` a `'radar'` one (call
  `plot.radar_factory(n)` first), `meteorology.hysplit` a cartopy `GeoAxes`.
  A wrong kind raises a `ValueError` that says which.

## Draw into your own axes

```python
import matplotlib.pyplot as plt
from AeroViz import DataBase
from AeroViz.plot import scatter

data = DataBase(load_data=True)   # bundled demo data; use your own frame

plt.style.use('seaborn-v0_8-paper')

fig, ax = plt.subplots(figsize=(10, 6))
scatter(data, x='BC', y='PM2.5', ax=ax)
ax.set_title('BC vs PM2.5')
ax.set_xlabel('BC (ug/m3)')
ax.set_ylabel('PM2.5 (ug/m3)')
```

## Multi-panel figures

```python
import numpy as np
from AeroViz import plot
from AeroViz.plot import scatter, box

data['month'] = data.index.month

fig, axes = plt.subplots(2, 2, figsize=(12, 10))

scatter(data, x='BC', y='PM2.5', ax=axes[0, 0])
box(data, x='month', y='BC', x_bins=np.arange(0, 13, 2), ax=axes[0, 1])
plot.diurnal_pattern(data, y='BC', ax=axes[1, 0])
plot.timeseries(data, y='BC', ax=axes[1, 1])

plt.tight_layout()
```

### Several templates side by side

```python
fig = plt.figure(figsize=(12, 5))
left, right = fig.subfigures(1, 2)
plot.optical.mie_contribution(1.8 + 0.1j, [550, 880], fig=left)
plot.optical.fRH_curves(ax=right.subplots())
```

## Saving

```python
fig.savefig('figure.png', dpi=300, bbox_inches='tight')     # raster
fig.savefig('figure.pdf', format='pdf', bbox_inches='tight') # vector
fig.savefig('figure.svg', format='svg', bbox_inches='tight')
```

The old `savefig=` parameters of `koschmieder`, `metal_heatmaps`,
`timeseries_stacked` and `meteorology.hysplit` still save, with a
`DeprecationWarning`.

## Fonts

These settings shape figures you create; a plot function drawing into your
`ax=` follows them.

```python
import matplotlib.pyplot as plt

plt.rcParams.update({
    'font.family': 'Arial',
    'font.size': 12,
    'axes.labelsize': 14,
    'axes.titlesize': 16,
    'xtick.labelsize': 12,
    'ytick.labelsize': 12,
    'legend.fontsize': 11,
})
```

## Colours

```python
# colour-blind-safe palette
colors = ['#0077BB', '#EE7733', '#009988', '#CC3311']

# or a ColorBrewer map
import matplotlib
cmap = matplotlib.colormaps['Set2']
```

## Figure widths

Common journal column widths:

| Journal | Single column | Double column |
|---|---|---|
| ACP | 8.3 cm | 17.6 cm |
| ES&T | 8.5 cm | 17.8 cm |
| JGR | 8.4 cm | 17.4 cm |

```python
fig, ax = plt.subplots(figsize=(3.27, 2.5))  # 8.3 cm single column
fig, ax = plt.subplots(figsize=(6.93, 4))    # 17.6 cm double column
```

## Related

- [Visualization](visualization.md) — the AeroViz plot functions and their inputs
- [Plot API](../api/plot/index.md)
