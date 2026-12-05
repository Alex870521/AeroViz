import math

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.pyplot import Figure, Axes
from pandas import DataFrame, Series
from scipy.ndimage import gaussian_filter

from AeroViz.plot.utils import *

__all__ = ['CBPF']


@set_figure(figsize=(4.3, 4))
def CBPF(df: DataFrame,
         WS: Series | str,
         WD: Series | str,
         val: Series | str | None = None,
         percentile: list | float | int | None = None,
         max_ws: float | None = 5,
         resolution: int = 50,
         sigma: float | tuple = 2,
         rlabel_pos: float = 30,
         bottom_text: str | bool | None = None,
         min_count: float = 0.1,
         ax: Axes | None = None,
         **kwargs
         ) -> tuple[Figure, Axes]:
    """Conditional bivariate probability function: where in wind speed/direction ``val`` is high.

    Parameters
    ----------
    df : DataFrame
        Data with wind speed, wind direction and ``val``.
    WS, WD : str
        Wind-speed (m/s) and wind-direction (degrees) columns.
    val : str, optional
        Pollutant column. Required with ``percentile``; without one the plot is
        the joint frequency of the wind itself and ``val`` only labels it.
    percentile : float or [low, high], optional
        Probability that ``val`` is above this percentile (or inside the
        range) given the wind; default ``None`` draws the joint frequency of
        wind speed and direction instead.
    max_ws : float, default 5
        Outer radius (m/s).
    resolution : int, default 50
        Grid cells per side.
    sigma : float or tuple, default 2
        Gaussian smoothing of the grid.
    rlabel_pos : float, default 30
        Angle of the speed labels.
    bottom_text : str or False, optional
        Caption under the plot. Default: a description of what is drawn
        (``CPF: >75th``); ``False`` for none.
    min_count : float, default 0.1
        Smoothed number of samples a cell needs to be drawn. Wind conditions
        that never (or almost never) occurred are left blank instead of being
        coloured as probability zero; one isolated sample smooths to about
        0.04 at ``sigma=2`` and is hidden, a handful together are shown.
    ax : Axes, optional
        Existing (ordinary, Cartesian) axes to draw into.

    Returns
    -------
    fig, ax
    """
    # conditional bivariate probability function (cbpf)
    # https://davidcarslaw.github.io/openair/reference/polarPlot.html
    # https://github.com/davidcarslaw/openair/blob/master/R/polarPlot.R
    if percentile is not None and val is None:
        raise ValueError("CBPF: percentile needs val, the column whose high values are being located")

    df = df.dropna(subset=[WS, WD] + ([val] if val is not None else []))

    u = df[WS].to_numpy(float) * np.sin(np.radians(df[WD].to_numpy(float)))
    v = df[WS].to_numpy(float) * np.cos(np.radians(df[WD].to_numpy(float)))

    u_bins = np.linspace(u.min(), u.max(), resolution)
    v_bins = np.linspace(v.min(), v.max(), resolution)
    X, Y = np.meshgrid(u_bins, v_bins)

    def count(selected=slice(None)) -> np.ndarray:
        """Samples per (v, u) cell; both end edges belong to the grid."""
        return np.histogram2d(v[selected], u[selected], bins=(v_bins, u_bins))[0]

    total = count()

    if percentile is None:
        selected, default_text = None, r'$PDF\ plot$'
    else:
        bounds = percentile if isinstance(percentile, (list, tuple)) else [percentile]
        if not 1 <= len(bounds) <= 2 or not all(0 <= p <= 100 for p in bounds):
            raise ValueError("Percentile must be between 0 and 100")

        values = df[val].to_numpy(float)
        if len(bounds) == 1:
            default_text = rf'$CPF:\ >{int(bounds[0])}^{{th}}$'
            selected = values >= np.quantile(values, bounds[0] / 100)
        else:
            default_text = rf'$CPF:\ {int(bounds[0])}^{{th}}\ to\ {int(bounds[1])}^{{th}}$'
            low, high = np.quantile(values, [bounds[0] / 100, bounds[1] / 100])
            selected = (values >= low) & (values < high)

    if bottom_text is None:
        bottom_text = default_text

    # Smooth the counts, not the ratio. The ratio is undefined where the wind
    # never blew that way; filling those cells with 0 before smoothing (what
    # this did before) dragged every probability next to a gap towards zero,
    # painted the unsampled corners as "probability 0", and let one lone
    # sample show up as a spot of probability 1. Smoothing numerator and
    # denominator separately gives a kernel-weighted proportion instead, and
    # the smoothed denominator says how much data stands behind each cell.
    support = gaussian_filter(total, sigma=sigma)
    with np.errstate(invalid='ignore', divide='ignore'):
        if selected is None:
            filtered_histogram = support / total.sum()
        else:
            filtered_histogram = gaussian_filter(count(selected), sigma=sigma) / support
    filtered_histogram[support < min_count] = np.nan

    if np.all(np.isnan(filtered_histogram)):
        raise ValueError("CBPF: no cell holds enough data to draw. Lower resolution or min_count.")

    # plot
    if ax is None:
        fig, ax = plt.subplots(**kwargs.get('fig_kws', {}))
        fig.subplots_adjust(left=0)
    else:
        fig = ax.get_figure()

    surf = ax.pcolormesh(X, Y, filtered_histogram, shading='auto', cmap='jet', antialiased=True)

    max_ws = max_ws or np.concatenate((abs(u), abs(v))).max()  # Get the maximum value of the wind speed

    radius_lst = np.arange(1, math.ceil(max_ws) + 1)  # Create a list of radius

    for i, radius in enumerate(radius_lst):
        circle = plt.Circle((0, 0), radius, fill=False, color='gray', linewidth=1, linestyle='--', alpha=0.5)
        ax.add_artist(circle)

        for angle, label in zip(range(0, 360, 90), ["E", "N", "W", "S"]):
            radian = np.radians(angle)
            line_x, line_y = radius * np.cos(radian), radius * np.sin(radian)

            if i + 2 == len(radius_lst):  # Add wind direction line and direction label at the edge of the circle
                ax.plot([0, line_x * 1.05], [0, line_y * 1.05], color='k', linestyle='-', linewidth=1, alpha=0.5)
                ax.text(line_x * 1.15, line_y * 1.15, label, ha='center', va='center')

        ax.text(radius * np.cos(np.radians(rlabel_pos)), radius * np.sin(np.radians(rlabel_pos)),
                str(radius) + ' m/s', ha='center', va='center', fontsize=8)

    for radius in range(math.ceil(max_ws) + 1, 10):
        circle = plt.Circle((0, 0), radius, fill=False, color='gray', linewidth=1, linestyle='--', alpha=0.5)
        ax.add_artist(circle)

    ax.set(xlim=(-max_ws * 1.02, max_ws * 1.02),
           ylim=(-max_ws * 1.02, max_ws * 1.02),
           xticks=[],
           yticks=[],
           xticklabels=[],
           yticklabels=[],
           aspect='equal')

    if bottom_text:
        ax.text(0.50, -0.05, str(bottom_text), fontweight='bold', fontsize=8, va='center', ha='center',
                transform=ax.transAxes)

    if val is not None:
        ax.text(0.5, 1.05, Unit(val), fontweight='bold', fontsize=12, va='center', ha='center', transform=ax.transAxes)

    cbar = ax.figure.colorbar(surf, ax=ax, label='Frequency' if percentile is None else 'Probability', pad=0.01, fraction=0.04)
    cbar.ax.yaxis.label.set_fontsize(8)
    cbar.ax.tick_params(labelsize=8)

    return fig, ax
