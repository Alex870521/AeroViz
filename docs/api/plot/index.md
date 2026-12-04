# Plot

`AeroViz.plot` needs the `plot` extra (`pip install "AeroViz[plot]"`). The
matplotlib functions return `(fig, ax)` and accept `ax=` to draw into an
existing axis; `timeseries_interactive` returns a Plotly figure.

| Page | Functions |
|---|---|
| [Basic charts](basic.md) | `scatter`, `linear_regression`, `multiple_linear_regression`, `box`, `bar`, `violin`, `pie`, `donuts`, `radar` |
| [Time series](timeseries.md) | `timeseries`, `timeseries_stacked`, `timeseries_template`, `timeseries_interactive` |
| [Size distribution](distribution.md) | `plot_dist`, `heatmap`, `heatmap_tms`, `three_dimension`, `curve_fitting` |
| [Meteorology](meteorology.md) | `meteorology.wind_rose`, `meteorology.CBPF`, `meteorology.hysplit` |
| [Optical](optical.md) | `optical.Q_plot`, `optical.RI_couple`, `optical.RRI_2D`, `optical.scattering_phase`, `optical.response_surface`, `optical.mie_contribution` |
| [Templates](templates.md) | `diurnal_pattern`, `corr_matrix`, `cross_corr_matrix`, `contour`, `koschmieder`, `ammonium_rich`, `metal_heatmaps` |

Worked usage — which input shape each function wants, the two `box` modes,
multi-panel figures — is in the guide: [Visualization](../../guide/visualization.md);
journal-ready styling is in [Publication figures](../../guide/publication-figures.md).
A picture of what each family produces is in the [Gallery](../../gallery.md).

