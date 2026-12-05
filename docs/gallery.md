# Gallery

What the plot families produce. Every example uses the bundled dataset
(`DataBase(load_data=True)`); swap in your own frame. The pictures under
Regression, Time series and Box are drawn by `scripts/build_gallery.py` from
the calls shown next to them.

### Wind rose and CBPF

![WindRose](assets/windrose_CBPF.png)

```python
from AeroViz import plot, DataBase

df = DataBase(load_data=True)

plot.meteorology.wind_rose(df, 'WS', 'WD', typ='bar')
plot.meteorology.wind_rose(df, 'WS', 'WD', 'PM2.5', typ='scatter')

plot.meteorology.CBPF(df, 'WS', 'WD', 'PM2.5')
plot.meteorology.CBPF(df, 'WS', 'WD', 'PM2.5', percentile=[75, 100])
```

### Regression

![Extinction, scattering and absorption against PM2.5, each with its fitted line](assets/gallery/linear_regression.png){ width="420" }

```python
plot.linear_regression(df, x='PM2.5', y='Extinction')
plot.linear_regression(df, x='PM2.5', y=['Extinction', 'Scattering', 'Absorption'])

plot.multiple_linear_regression(df, x=['AS', 'AN', 'OM', 'EC', 'SS', 'Soil'], y=['Extinction'])
plot.multiple_linear_regression(df, x=['NO', 'NO2', 'CO', 'PM1'], y=['PM2.5'])
```

### Time series

![Extinction and scattering, 50-point rolling mean](assets/gallery/timeseries.png)

![Wind speed coloured by wind direction](assets/gallery/timeseries_scatter.png)

```python
plot.timeseries(df,
                y=['Extinction', 'Scattering'],
                color=[None, None],
                style=['line', 'line'],
                times=('2021-02-01', '2021-03-31'), ylim=[0, None], ylim2=[0, None], rolling=50,
                inset_kws2=dict(bbox_to_anchor=(1.12, 0, 1.2, 1)))

plot.timeseries(df, y='WS', color='WD', style='scatter', times=('2021-02-01', '2021-03-31'),
                scatter_kws=dict(cmap='hsv'), cbar_kws=dict(ticks=[0, 90, 180, 270, 360]),
                ylim=[0, None])

plot.timeseries_template(df.loc['2021-02-01':'2021-03-31'])
```

### Box and diurnal pattern

| **Box, binned by RH** | **Diurnal pattern** |
|:---:|:---:|
| ![Extinction in six RH bins](assets/gallery/box.png) | ![PM2.5 by hour of day](assets/gallery/diurnal_pattern.png) |

```python
plot.box(df, x='RH', y='Extinction', x_bins=[0, 50, 60, 70, 80, 90, 100])
plot.diurnal_pattern(df, y='PM2.5')
```

### Particle size distribution

!!! info
    The distribution plots take SMPS / APS data in `dX/dlogDp` units — exactly
    what `RawDataReader` returns — and can be converted to surface-area and
    volume weightings; with chemical composition the same matrix feeds the Mie
    extinction calculation.

![PNSD](assets/OverPSD.png)

```python
PNSD = DataBase(load_PSD=True)

plot.distribution.heatmap(PNSD, unit='Number')
plot.distribution.psd_timeseries(PNSD, unit='Number', freq='60d')
```

### Other

| **Three-dimensional PSD** | **Correlation matrix** | **Multiple linear regression** |
|:---:|:---:|:---:|
| ![PSD 3D](assets/psd_3D.png) | ![Correlation Matrix](assets/corr_matrix.png) | ![IMPROVE MLR](assets/IMPROVE_MLR.png) |
| **Pie and donut** | **Donuts** | **Scatter** |
| ![IMPROVE donuts](assets/IMPROVE_donut.png) | ![IMPROVE bar](assets/IMPROVE_donuts.png) | ![scatter](assets/scatter.png) |

| **Mie efficiency (Q)** | **Mass extinction efficiency** |
|:---:|:---:|
| ![Mie Q](assets/Mie_Q.png) | ![Mie MEE](assets/Mie_MEE.png) |
