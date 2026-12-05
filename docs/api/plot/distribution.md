# Size distribution

Heatmaps, per-scan curves and 3-D views of dN/dS/dV/dlogDp matrices, plus
lognormal curve fitting and log-probability plots (median diameter and GSD
read off a straight line). Input is the matrix `RawDataReader('SMPS' | 'APS')`
returns (index = time, columns = diameters). Usage:
[Visualization](../../guide/visualization.md#advanced-charts).

`heatmap_tms` is the older name of `psd_timeseries` and still works.

| `heatmap and psd_timeseries` |
|:---:|
| ![Size-distribution heatmap and time series](../../assets/OverPSD.png) |

::: AeroViz.plot.distribution.plot_dist

::: AeroViz.plot.distribution.heatmap

::: AeroViz.plot.distribution.psd_timeseries

::: AeroViz.plot.distribution.three_dimension

::: AeroViz.plot.distribution.curve_fitting

::: AeroViz.plot.distribution.log_probability

::: AeroViz.plot.distribution.cumulative_fraction
