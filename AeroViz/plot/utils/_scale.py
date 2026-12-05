"""Probability-paper axis scale (``'probability'``, alias ``'ppf'``).

Maps a cumulative fraction ``p`` (0–1) through the standard-normal quantile
function, so a normal distribution's CDF plots as a straight line. With a log
diameter axis on the other side this is log-probability paper: a log-normal
size distribution is a straight line whose 50 % point is the median diameter
and whose slope gives the geometric standard deviation (D84.13 / D50).

Importing ``AeroViz.plot`` registers the scale::

    ax.set_xscale('probability')
"""
import numpy as np
from matplotlib import scale as mscale
from matplotlib import transforms as mtransforms
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
from scipy.stats import norm

__all__ = ['ProbabilityScale']

_EPS = 1e-6
_TICKS = np.array([.001, .01, .05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95, .99, .999])


def _percent(x, pos=None) -> str:
    pct = 100 * x
    return f'{pct:g}'


class _ProbitTransform(mtransforms.Transform):
    input_dims = output_dims = 1

    def transform_non_affine(self, a) -> np.ndarray:
        return norm.ppf(np.clip(a, _EPS, 1 - _EPS))

    def inverted(self):
        return _InverseProbitTransform()


class _InverseProbitTransform(mtransforms.Transform):
    input_dims = output_dims = 1

    def transform_non_affine(self, a) -> np.ndarray:
        return norm.cdf(a)

    def inverted(self):
        return _ProbitTransform()


class ProbabilityScale(mscale.ScaleBase):
    """Normal-probability axis for cumulative fractions in (0, 1); ticks in %."""

    name = 'probability'

    def __init__(self, axis, **kwargs) -> None:
        super().__init__(axis)

    def get_transform(self) -> _ProbitTransform:
        return _ProbitTransform()

    def set_default_locators_and_formatters(self, axis) -> None:
        axis.set_major_locator(FixedLocator(list(_TICKS)))
        axis.set_major_formatter(FuncFormatter(_percent))
        axis.set_minor_locator(NullLocator())

    def limit_range_for_scale(self, vmin, vmax, minpos) -> tuple:
        return max(vmin, _EPS), min(vmax, 1 - _EPS)


class _PPFScale(ProbabilityScale):
    name = 'ppf'


mscale.register_scale(ProbabilityScale)
mscale.register_scale(_PPFScale)
