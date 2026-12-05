# AeroViz

A modern Python package for aerosol data processing and visualization

<div class="card-container">
    <div class="doc-card">
        <div class="card-icon">
            <i class="fa fa-flag-checkered"></i>
        </div>
        <div class="card-title">Getting started</div>
        <div class="card-desc">
            New to AeroViz? Install it, run one example on the bundled data, then read your own instrument files.
        </div>
        <div class="card-action">
            <a href="guide/" class="card-button">To Getting Started</a>
        </div>
    </div>
    <div class="doc-card">
        <div class="card-icon">
            <i class="fa fa-book"></i>
        </div>
        <div class="card-title">Reading your data</div>
        <div class="card-desc">
            Every RawDataReader parameter, the quality checks it runs, the files it writes and the errors people meet first.
        </div>
        <div class="card-action">
            <a href="guide/rawdatareader/" class="card-button">To RawDataReader usage</a>
        </div>
    </div>
    <div class="doc-card">
        <div class="card-icon">
            <i class="fa fa-wand-magic-sparkles"></i>
        </div>
        <div class="card-title">API reference</div>
        <div class="card-desc">
            The reference guide contains detailed descriptions of the functions, classes, and methods included in AeroViz. It assumes that you have an understanding of the key concepts.
        </div>
        <div class="card-action">
            <a href="api/" class="card-button">To the reference guide</a>
        </div>
    </div>
    <div class="doc-card">
        <div class="card-icon">
            <img src="assets/icon.svg" alt="AeroViz Icon" width="39" height="39">
        </div>
        <div class="card-title">AeroViz</div>
        <div class="card-desc">
            A platform for real-time monitoring, offering data visualization and analytical insights.
        </div>
        <div class="card-action">
            <a href="https://aeroviz.org/" class="card-button">Visit Website</a>
        </div>
    </div>

</div>

## **Quick Start**

Runs as it is, on the two months of hourly data shipped with the package:

```bash
pip install "AeroViz[plot]"
```

```python
from AeroViz import DataBase, plot

df = DataBase(load_data=True)          # a pandas DataFrame, 2021-02 to 2021-03
plot.timeseries(df, y='PM2.5')
plot.scatter(df, x='PM2.5', y='Extinction')
```

With your own instrument files, one instrument per folder:

```python
from AeroViz import RawDataReader, plot

df = RawDataReader('AE33', '/data/XX_AE33',      # folder named <STATION>_<INSTRUMENT>
                   start='2024-01-01', end='2024-12-31', mean_freq='1h')

plot.timeseries(df, y='eBC')
```

What the output looks like, and how to prepare the folder: [Getting Started](guide/index.md).

## **Key Features**

AeroViz is a comprehensive Python package designed for aerosol data processing and visualization. It provides a unified
interface for handling data from various aerosol instruments, performing quality control, and creating publication-ready
visualizations.

- **Unified Data Interface**: Standardized data structures and built-in quality control across multiple instrument types
- **Advanced Processing**: Customizable processing pipelines with automated corrections and statistical analysis tools
- **Publication-Ready Visualization**: High-resolution plots with extensive customization options

## **Documentation**

- [Installation](installation.md) — base install, optional extras, building from source
- [Getting Started](guide/index.md) — prepare a folder, first read, first plot
- [Reading Data](guide/rawdatareader.md) — every `RawDataReader` parameter; [QC settings](guide/reader-qc.md), [outputs and cache](guide/reader-outputs.md), [common errors](guide/reader-troubleshooting.md); [Data Levels](guide/data-levels.md) for what the reader did to your data
- Analysis tutorials — [size distribution](guide/size_distribution.md), [optical closure](guide/optical_closure.md), [chemistry](guide/chemical_analysis.md), [VOC](guide/voc_analysis.md)
- [API Reference](api/index.md) — every function, every instrument
- [Changelog](CHANGELOG.md)

## **Gallery**

![WindRose and CBPF](assets/windrose_CBPF.png)

More in the [Gallery](gallery.md): regressions, time series, size-distribution
heatmaps, correlation matrices, Mie curves.

## **Contributing**

AeroViz is open source (MIT). Bug reports, feature requests and new instrument
readers are welcome — see [Contributing](contributing.md), and
[Citation & License](citation.md) if you use it in a publication.
