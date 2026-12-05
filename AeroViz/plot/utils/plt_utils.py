import warnings
from functools import lru_cache, wraps
from typing import Literal

import matplotlib.pyplot as plt
from matplotlib.figure import Figure, FigureBase
from matplotlib.pyplot import Axes

__all__ = ['set_figure', 'combine_legends', 'auto_label_pct', 'require_projection', 'renamed_kwargs',
           'deprecated_savefig']


_FONTS = ['Times New Roman', 'Times', 'Nimbus Roman', 'DejaVu Serif']


@lru_cache(maxsize=1)
def _serif() -> str:
    """First installed font of ``_FONTS`` (DejaVu Serif ships with matplotlib)."""
    from matplotlib import font_manager
    installed = {f.name for f in font_manager.fontManager.ttflist}
    return next((f for f in _FONTS if f in installed), 'DejaVu Serif')


def _style(figsize, fs, fw, autolayout) -> dict:
    """The rcParams every AeroViz figure is drawn with (applied only while plotting)."""
    style = {
        'mathtext.fontset': 'custom',
        'mathtext.rm': _serif(),
        'mathtext.it': f'{_serif()}:italic',
        'mathtext.bf': f'{_serif()}:bold',
        # the slots AeroViz labels never use, pinned to fonts matplotlib ships,
        # so building the fontset does not hit an odd system cursive font
        'mathtext.cal': 'DejaVu Serif:italic',
        'mathtext.sf': 'DejaVu Sans',
        'mathtext.tt': 'DejaVu Sans Mono',
        'mathtext.default': 'regular',
        # a concrete installed name (not the generic 'serif'), so text keeps it
        # however the figure is drawn later, and a machine without Times New
        # Roman falls back quietly instead of a findfont warning per text
        'font.family': _serif(),
        'font.weight': fw or 'normal',
        'font.size': fs or 8,
        'axes.titlesize': 'large',
        'axes.titleweight': 'bold',
        'axes.labelweight': 'bold',
        'axes.prop_cycle': plt.cycler(color=['b', 'g', 'r', 'c', 'm', 'y', 'k']),
        'xtick.labelsize': 'medium',
        'ytick.labelsize': 'medium',
        'legend.loc': 'best',
        'legend.frameon': False,
        'legend.fontsize': 'small',
        'legend.title_fontsize': 'medium',
        'legend.handlelength': 1.5,
        'legend.labelspacing': 0.7,
        'figure.figsize': figsize or (4, 4),
        'figure.dpi': 600,
        'figure.autolayout': autolayout,
    }
    if not autolayout:
        style.update({'figure.subplot.left': 0.1, 'figure.subplot.right': 0.875,
                      'figure.subplot.top': 0.875, 'figure.subplot.bottom': 0.125})
    return style


# read when the file is written, i.e. after the plot function has returned
_SAVE_STYLE: dict = {'savefig.dpi': 600, 'savefig.transparent': True, 'savefig.bbox': 'tight'}


def _figures_in(result):
    items = result if isinstance(result, tuple) else (result,)
    for item in items:
        if isinstance(item, FigureBase):   # Figure or SubFigure: style the root
            yield item.figure


def _keep_style(fig: Figure, style: dict) -> None:
    """Make later draws and ``fig.savefig`` of this figure use ``style`` too.

    Text objects resolve some rcParams (tick labels, mathtext) when the figure
    is drawn, which for a notebook or a later ``savefig`` happens after the
    plot function has returned and the style context is gone. Wrapping this
    figure's own ``draw`` / ``savefig`` keeps its look without touching the
    global rcParams.
    """
    if getattr(fig, '_aeroviz_style', None) is not None:
        setattr(fig, '_aeroviz_style', style)
        return
    setattr(fig, '_aeroviz_style', style)
    draw, savefig = fig.draw, fig.savefig

    def styled_draw(renderer):
        with plt.rc_context(getattr(fig, '_aeroviz_style')):
            return draw(renderer)

    def styled_savefig(*args, **kwargs):
        with plt.rc_context({**getattr(fig, '_aeroviz_style'), **_SAVE_STYLE}):
            return savefig(*args, **kwargs)

    # Per-instance wrappers, on purpose: only this figure keeps the style.
    setattr(fig, 'draw', styled_draw)
    setattr(fig, 'savefig', styled_savefig)


def set_figure(func=None,
               *,
               figsize: tuple | None = None,
               fs: int | None = None,
               fw: str = None,
               autolayout: bool = True):
    """Draw the decorated plot function with the AeroViz style.

    The style is applied with ``plt.rc_context``, so the caller's own
    rcParams are left exactly as they were; the returned figure keeps the
    style for later redraws and ``fig.savefig`` (600 dpi, transparent,
    tight bbox). When the caller passes ``ax=`` or ``fig=``, the plot is
    drawn into their figure with their style and nothing is applied.

    Every decorated function also accepts ``show=True`` to call
    ``plt.show()`` once it has drawn; by default nothing is shown, so the
    caller can keep editing ``fig`` / ``ax`` (notebooks display the figure
    automatically).
    """
    def decorator(_func):
        @wraps(_func)
        def wrapper(*args, show: bool = False, **kwargs):
            if kwargs.get('ax') is not None or kwargs.get('fig') is not None:
                # drawing into the caller's figure: follow the caller's style
                result = _func(*args, **kwargs)
            else:
                style = _style(figsize, fs, fw, autolayout)
                with plt.rc_context(style):
                    result = _func(*args, **kwargs)
                for fig in _figures_in(result):
                    _keep_style(fig, style)
            if show:
                plt.show()
            return result

        return wrapper

    if func is None:
        return decorator

    return decorator(func)


def renamed_kwargs(**old_to_new: str):
    """Accept a parameter's old keyword name for one release, with a DeprecationWarning."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            for old, new in old_to_new.items():
                if old in kwargs:
                    if new in kwargs:
                        raise TypeError(f"{func.__name__}() got both {old!r} and {new!r}")
                    warnings.warn(f"{func.__name__}({old}=...) is deprecated; use {new}=...",
                                  DeprecationWarning, stacklevel=3)
                    kwargs[new] = kwargs.pop(old)
            return func(*args, **kwargs)

        return wrapper

    return decorator


def deprecated_savefig(fig, savefig, func: str) -> None:
    """Old ``savefig=`` parameters: still save, but point to ``fig.savefig``."""
    if savefig:
        warnings.warn(f"{func}(savefig=...) is deprecated; call fig.savefig(...) on the returned figure",
                      DeprecationWarning, stacklevel=4)
        fig.savefig(savefig)


def require_projection(ax: Axes, projection: str, func: str) -> None:
    """Raise if a caller-supplied ``ax`` is not of the projection ``func`` draws on.

    Create a matching one with ``fig.add_subplot(..., projection=projection)``.
    """
    name = getattr(ax, 'name', None)
    ok = hasattr(ax, 'projection') if projection == 'cartopy' else name == projection
    if not ok:
        raise ValueError(f"{func}: ax must be a {projection!r} axes, got {name!r}; create it with "
                         f"fig.add_subplot(..., projection=...)")


def combine_legends(axes_list: list[Axes]) -> tuple[list, list]:
    return (
        [legend for axes in axes_list for legend in axes.get_legend_handles_labels()[0]],
        [label for axes in axes_list for label in axes.get_legend_handles_labels()[1]]
    )


def auto_label_pct(pct,
                   symbol: bool = True,
                   include_pct: bool = False,
                   ignore: Literal["inner", "outer"] = 'inner',
                   value: float = 2) -> str:
    if not symbol:
        return ''
    cond = pct <= value if ignore == 'inner' else pct > value
    label = '' if cond else '{:.1f}'.format(pct)
    return '' if label == '' else label + '%' if include_pct else label
