from typing import Any, Literal

import matplotlib.pyplot as plt
import numpy as np
import windrose
from matplotlib.pyplot import Figure, Axes
from pandas import DataFrame, Series

from AeroViz.plot.utils import *

__all__ = ['wind_rose']


def _windrose_axes(ax, figsize) -> tuple[Any, Any]:      # a WindroseAxes, which matplotlib's stubs do not know
    if ax is None:
        fig, ax = plt.subplots(figsize=figsize, subplot_kw={'projection': 'windrose'})
        fig.subplots_adjust(left=0)
        return fig, ax
    require_projection(ax, 'windrose', 'wind_rose')
    return ax.get_figure(), ax


@set_figure(figsize=(4.3, 4))
def wind_rose(df: DataFrame,
              WS: Series | str,
              WD: Series | str,
              val: Series | str | None = None,
              typ: Literal['bar', 'scatter'] = 'scatter',
              rlabel_pos: float = 30,
              ax: Axes | None = None,
              **kwargs
              ) -> tuple[Figure, Axes]:
    """Wind rose: wind-speed frequency bars, or points coloured by ``val``.

    Parameters
    ----------
    df : DataFrame
        Data with wind speed, wind direction and (for ``typ='scatter'``) ``val``.
    WS, WD : str
        Wind-speed (m/s) and wind-direction (degrees) columns.
    val : str, optional
        Column that colours the points; required for ``typ='scatter'``.
    typ : {'bar', 'scatter'}, default 'scatter'
        Frequency rose by speed bins, or a scatter rose.
    rlabel_pos : float, default 30
        Angle of the radial labels.
    ax : Axes, optional
        Existing **windrose** axes, e.g.
        ``fig.add_subplot(projection='windrose')`` after ``import windrose``.

    Returns
    -------
    fig, ax
    """
    # conditional bivariate probability function (cbpf) python
    # https://davidcarslaw.github.io/openair/reference/polarPlot.html
    # https://github.com/davidcarslaw/openair/blob/master/R/polarPlot.R
    windrose.WindroseAxes._info = 'WindroseAxes'

    df = df.dropna(subset=[WS, WD] + ([val] if val is not None else []))

    radius = df[WS].to_numpy()
    theta = df[WD].to_numpy()
    radian = np.radians(theta)
    values = df[val].to_numpy() if val is not None else None

    # In this case, the windrose is a simple frequency diagram,
    # the function automatically calculates the radians of the given wind direction.
    if typ == 'bar':
        fig, ax = _windrose_axes(ax, figsize=(5.5, 4))
        
        ax.bar(theta, radius, bins=[0, 1, 2, 3], normed=True, colors=['#0F1035', '#365486', '#7FC7D9', '#DCF2F1'])
        ax.set(
            ylim=(0, 30),
            yticks=[0, 15, 30],
            yticklabels=['', '15 %', '30 %'],
            rlabel_position=rlabel_pos
        )
        ax.set_thetagrids(angles=[0, 45, 90, 135, 180, 225, 270, 315],  # type: ignore[union-attr]  # polar axes
                          labels=["E", "NE", "N", "NW", "W", "SW", "S", "SE"])

        ax.legend(units='m/s', bbox_to_anchor=[1.1, 0.5], loc='center left', ncol=1)

    # In this case, the windrose is a scatter plot,
    # in contrary, this function does not calculate the radians, so user have to input the radian.
    else:
        if values is None:
            raise ValueError("wind_rose(typ='scatter') colours points by `val`; pass val=<column>, "
                             "or typ='bar' for a plain wind-frequency rose")
        fig, ax = _windrose_axes(ax, figsize=(5, 4))
        
        scatter = ax.scatter(radian, radius, s=15, c=values, vmax=np.nanquantile(values, 0.90), edgecolors='none',
                             cmap='jet', alpha=0.8)
        ax.set(
            ylim=(0, 7),
            yticks=[1, 3, 5, 7],
            yticklabels=['1 m/s', '3 m/s', '5 m/s', '7 m/s'],
            rlabel_position=rlabel_pos,
            theta_direction=-1,
            theta_zero_location='N',
            title=kwargs.get('title', None)
        )
        ax.set_thetagrids(angles=[0, 45, 90, 135, 180, 225, 270, 315],  # type: ignore[union-attr]  # polar axes
                          labels=["N", "NE", "E", "SE", "S", "SW", "W", "NW"])

        ax.figure.colorbar(scatter, ax=ax, label=Unit(val), pad=0.1, fraction=0.04)

    return fig, ax
