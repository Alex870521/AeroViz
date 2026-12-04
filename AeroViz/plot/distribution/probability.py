"""Log-probability plot of a particle size distribution."""
from typing import Literal

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.pyplot import Figure, Axes
from pandas import DataFrame, Series
from scipy.stats import norm

from AeroViz.plot.utils import *

__all__ = ['log_probability', 'cumulative_fraction']

_WEIGHT = {
    'number': lambda d: np.ones_like(d),
    'surface': lambda d: np.pi * d ** 2,
    'volume': lambda d: np.pi / 6 * d ** 3,
}
_MEDIAN_NAME = {'number': 'CMD', 'surface': 'SMD', 'volume': 'VMD'}


def cumulative_fraction(psd: Series | DataFrame,
                        weighting: Literal['number', 'surface', 'volume'] = 'number') -> Series:
    """Cumulative fraction below each diameter, from a dN/dlogDp distribution.

    Parameters
    ----------
    psd : Series or DataFrame
        dN/dlogDp with diameters as the index (Series) or the columns
        (DataFrame, e.g. a reader result; rows are averaged first).
    weighting : {'number', 'surface', 'volume'}
        Moment to accumulate: dN, dS = π·D²·dN or dV = π/6·D³·dN.

    Returns
    -------
    Series
        Cumulative fraction (0–1) indexed by diameter, evaluated at each bin's
        midpoint (half of the bin's own share counted).
    """
    if weighting not in _WEIGHT:
        raise ValueError(f"weighting must be one of {list(_WEIGHT)}, got {weighting!r}")
    ser = psd.mean(numeric_only=True) if isinstance(psd, DataFrame) else psd
    ser = ser.copy()
    ser.index = ser.index.astype(float)
    ser = ser.sort_index().dropna()
    if len(ser) < 3:
        raise ValueError("need at least three size bins with data")

    dp = ser.index.to_numpy()
    dlogdp = np.gradient(np.log10(dp))
    share = ser.to_numpy() * _WEIGHT[weighting](dp) * dlogdp
    total = share.sum()
    if not total > 0:
        raise ValueError("the distribution sums to zero")
    cum = (np.cumsum(share) - share / 2) / total
    return Series(cum, index=dp, name=f'cumulative {weighting} fraction')


def _diameter_at(cum: Series, p: float) -> float:
    """Diameter where the cumulative fraction reaches ``p`` (log-probit interpolation)."""
    z, logd = norm.ppf(np.clip(cum.to_numpy(), 1e-6, 1 - 1e-6)), np.log(cum.index.to_numpy())
    order = np.argsort(z)
    return float(np.exp(np.interp(norm.ppf(p), z[order], logd[order])))


@set_figure
def log_probability(psd: Series | DataFrame,
                    weighting: Literal['number', 'surface', 'volume'] = 'number',
                    unit: str = 'nm',
                    ax: Axes | None = None,
                    **kwargs) -> tuple[Figure, Axes]:
    """Plot a size distribution on log-probability paper.

    The cumulative fraction below each diameter goes on a normal-probability
    axis and the diameter on a log axis, so a log-normal mode is a straight
    line. The median diameter (50 %) and the geometric standard deviation
    D84.13 / D50 are read off the curve and shown in the legend.

    Parameters
    ----------
    psd : Series or DataFrame
        dN/dlogDp, diameters as the index (Series) or the columns (DataFrame;
        rows are averaged), e.g. ``RawDataReader('SMPS', ...)`` output.
    weighting : {'number', 'surface', 'volume'}, default 'number'
        Which moment to accumulate.
    unit : str, default 'nm'
        Diameter unit for the axis label and legend.
    ax : Axes, optional
        Existing axes to draw into.
    **kwargs
        ``color``, ``label``, ``xlim`` (fractions), ``ylim`` (diameters),
        ``fig_kws``.

    Returns
    -------
    fig, ax

    Examples
    --------
    >>> from AeroViz import plot, DataBase
    >>> plot.distribution.log_probability(DataBase(load_PSD=True), weighting='volume')
    """
    cum = cumulative_fraction(psd, weighting)
    d50, d84 = _diameter_at(cum, 0.5), _diameter_at(cum, 0.8413)
    name = _MEDIAN_NAME[weighting]

    fig, ax = plt.subplots(**{'figsize': (4, 4), **kwargs.get('fig_kws', {})}) if ax is None \
        else (ax.get_figure(), ax)

    inside = (cum > 1e-4) & (cum < 1 - 1e-4)
    label = kwargs.get('label', f'{name} = {d50:.3g} {unit}, GSD = {d84 / d50:.2f}')
    ax.plot(cum[inside].to_numpy(), cum[inside].index, '-o', ms=2,
            color=kwargs.get('color', 'k'), label=label)
    ax.axvline(0.5, color='gray', lw=0.6, ls='--')

    ax.set_xscale('probability')
    ax.set_yscale('log')
    ax.set(xlim=kwargs.get('xlim', (0.001, 0.999)),
           ylim=kwargs.get('ylim', (None, None)),
           xlabel=f'Cumulative {weighting} fraction below size (%)',
           ylabel=f'Particle diameter ({unit})')
    ax.grid(color='gray', lw=0.3, alpha=0.5)
    ax.legend(loc='upper left', frameon=False)

    return fig, ax
