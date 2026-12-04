# AeroViz

A modern Python package for aerosol data processing and visualization

<div class="card-container">
    <div class="doc-card">
        <div class="card-icon">
            <i class="fa fa-flag-checkered"></i>
        </div>
        <div class="card-title">Getting started</div>
        <div class="card-desc">
            New to AeroViz? Check out the Beginner's Guide. It contains an introduction to AeroViz's main features and examples to get you started quickly.
        </div>
        <div class="card-action">
            <a href="guide/" class="card-button">To the beginner's guide</a>
        </div>
    </div>
    <div class="doc-card">
        <div class="card-icon">
            <i class="fa fa-book"></i>
        </div>
        <div class="card-title">User guide</div>
        <div class="card-desc">
            The user guide provides in-depth information on key concepts of AeroViz with detailed explanations of data processing and visualization capabilities.
        </div>
        <div class="card-action">
            <a href="guide/rawdatareader/" class="card-button">To the user guide</a>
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

```python
from AeroViz import RawDataReader, plot

# One instrument per folder, named <STATION>_<INSTRUMENT>
df = RawDataReader('AE33', '/data/NZ_AE33',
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
- [Reading Data](guide/rawdatareader.md) — every `RawDataReader` parameter, outputs, common errors; [Data Levels](guide/data-levels.md) for what the reader did to your data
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
