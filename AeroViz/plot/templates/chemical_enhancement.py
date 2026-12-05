"""Species concentrations side by side across pollution states."""
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.pyplot import Figure, Axes
from pandas import DataFrame

from AeroViz.plot.utils import *

__all__ = ['chemical_enhancement']

_STATE_ORDER = ['Clean', 'Transition', 'Event']


@set_figure(figsize=(6, 3))
def chemical_enhancement(df_mean: DataFrame,
                         df_std: DataFrame | None = None,
                         states: list[str] | None = None,
                         species: list[str] | None = None,
                         secondary: list[str] | None = None,
                         ax: Axes | None = None,
                         **kwargs) -> tuple[Figure, Axes]:
    """Grouped bars of each species per pollution state, with enhancement ratios.

    One group of bars per species, one bar per state, darker for later states.
    Above each bar from the second state on, the ratio to the previous state
    (e.g. Event / Transition) is printed, which is what makes a species'
    *enhancement* during an episode readable. Species with much larger values
    (``secondary``, e.g. ALWC) go on a right axis behind a dashed separator.

    Parameters
    ----------
    df_mean : DataFrame
        Mean concentration, one row per state and one column per species —
        exactly the first frame ``DataClassifier(df, by='State')`` returns.
    df_std : DataFrame, optional
        Same shape, drawn as upward error bars (the second frame from
        ``DataClassifier``).
    states : list of str, optional
        Rows to show, in order. Default: ``Clean``, ``Transition``, ``Event``
        when present, otherwise every row except ``Total``.
    species : list of str, optional
        Columns to show, in order. Default: all columns.
    secondary : list of str, optional
        Columns for the right axis. Default: ``['ALWC']`` if it is among
        ``species``, else none.
    ax : Axes, optional
        Existing axes to draw into.
    **kwargs
        ``ylim``, ``y2lim``, ``colors`` (one per species), ``unit``
        (default ``'µg/m³'``), ``title``, ``fig_kws``.

    Returns
    -------
    fig, ax
        The right axis, when used, is ``ax.right_ax``.

    Examples
    --------
    >>> from AeroViz import plot, DataBase
    >>> from AeroViz.tools import DataClassifier
    >>> df = DataBase(load_data=True)
    >>> mean, std = DataClassifier(df[['AS', 'AN', 'POC', 'SOC', 'Soil', 'SS', 'EC', 'ALWC']],
    ...                            by='State', df_support=df)
    >>> plot.chemical_enhancement(mean, std)
    """
    if states is None:
        states = [s for s in _STATE_ORDER if s in df_mean.index] or \
                 [s for s in df_mean.index if s != 'Total']
    missing = [s for s in states if s not in df_mean.index]
    if missing:
        raise KeyError(f"chemical_enhancement: states {missing} not in df_mean's index")
    species = list(species or df_mean.columns)
    if secondary is None:
        secondary = ['ALWC'] if 'ALWC' in species else []
    primary = [s for s in species if s not in secondary]
    ordered = primary + [s for s in secondary if s in species]

    mean = df_mean.loc[states, ordered]
    std = df_std.loc[states, ordered] if df_std is not None else None

    fig, ax = plt.subplots(**kwargs.get('fig_kws', {})) if ax is None else (ax.get_figure(), ax)
    ax2 = ax.twinx() if secondary else None

    n_state = len(states)
    width = 0.8 / n_state
    x = np.arange(len(ordered), dtype=float)
    colors = kwargs.get('colors', (Color.colors3 + Color.colors2)[:len(ordered)])
    alphas = np.linspace(0.45, 1.0, n_state)

    for i, state in enumerate(states):
        offset = (i - (n_state - 1) / 2) * width
        for j, sp in enumerate(ordered):
            target = ax2 if (ax2 is not None and sp in secondary) else ax
            val = mean.loc[state, sp]
            err = None if std is None else [[0], [std.loc[state, sp]]]
            target.bar(x[j] + offset, val, width=width * 0.9, yerr=err, capsize=1.5,
                       color=colors[j], alpha=alphas[i], edgecolor='none',
                       error_kw={'elinewidth': 0.5}, label=state if j == 0 else None)
            if i > 0:
                prev = mean.loc[states[i - 1], sp]
                if prev and np.isfinite(prev) and np.isfinite(val):
                    top = val + (std.loc[state, sp] if std is not None and np.isfinite(std.loc[state, sp]) else 0)
                    target.text(x[j] + offset, top, f'{val / prev:.2f}', ha='center', va='bottom',
                                fontsize=6, rotation=90)

    unit = kwargs.get('unit', 'µg/m³')
    high = mean if std is None else mean + std.fillna(0)

    def _headroom(cols) -> tuple:  # room above the tallest bar for the rotated ratio label
        top = high[cols].max().max() if cols else np.nan
        return (0, top * 1.18) if np.isfinite(top) and top > 0 else (0, None)

    ax.set(xticks=x, xticklabels=ordered, xlim=(-0.6, len(ordered) - 0.4),
           ylabel=f'Mass concentration ({unit})', ylim=kwargs.get('ylim', _headroom(primary)))
    if ax2 is not None:
        ax.axvline(len(primary) - 0.5, color='k', ls='--', lw=0.6)
        ax2.set(ylabel=f'{", ".join(secondary)} ({unit})', ylim=kwargs.get('y2lim', _headroom([c for c in secondary if c in ordered])))
        setattr(ax, 'right_ax', ax2)

    # one legend entry per state, in grey so it does not suggest a species colour
    handles = [plt.Rectangle((0, 0), 1, 1, color='0.3', alpha=a) for a in alphas]
    ax.legend(handles, states, frameon=False, loc='upper left')
    ax.set_title(kwargs.get('title', 'Chemical enhancement'))

    return fig, ax
