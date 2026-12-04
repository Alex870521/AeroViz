# Plot

`AeroViz.plot` needs the `plot` extra (`pip install "AeroViz[plot]"`). The
matplotlib functions return `(fig, ax)`, accept `ax=` to draw into an
existing axis (the multi-panel templates take `fig=`), leave your
`rcParams` alone and don't call `plt.show()` — see
[Publication Figures](../../guide/publication-figures.md#what-a-plot-function-does-and-doesnt-do-to-matplotlib).
`timeseries_interactive` returns a Plotly figure.

| Page | Functions |
|---|---|
| [Basic charts](basic.md) | `scatter`, `linear_regression`, `multiple_linear_regression`, `box`, `bar`, `violin`, `pie`, `donuts`, `radar` |
| [Time series](timeseries.md) | `timeseries`, `timeseries_stacked`, `timeseries_template`, `timeseries_interactive` |
| [Size distribution](distribution.md) | `plot_dist`, `heatmap`, `psd_timeseries`, `three_dimension`, `curve_fitting`, `log_probability`, `cumulative_fraction` |
| [Meteorology](meteorology.md) | `meteorology.wind_rose`, `meteorology.CBPF`, `meteorology.hysplit` |
| [Optical](optical.md) | `optical.mie_efficiency`, `optical.imaginary_index_effect`, `optical.refractive_index_map`, `optical.scattering_phase`, `optical.response_surface`, `optical.mie_contribution`, `optical.fRH_curves` |
| [Templates](templates.md) | `diurnal_pattern`, `corr_matrix`, `cross_corr_matrix`, `contour`, `koschmieder`, `ammonium_rich`, `metal_heatmaps`, `event_evolution`, `chemical_enhancement` |

Worked usage — which input shape each function wants, the two `box` modes,
multi-panel figures — is in the guide: [Visualization](../../guide/visualization.md);
journal-ready styling is in [Publication figures](../../guide/publication-figures.md).
A picture of what each family produces is in the [Gallery](../../gallery.md).

