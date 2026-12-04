"""Day/night evolution of a pollution event."""
import matplotlib.pyplot as plt
from matplotlib.pyplot import Figure, Axes
from pandas import DataFrame, date_range

from AeroViz.plot.utils import *

__all__ = ['event_evolution']


@set_figure(figsize=(12, 5))
def event_evolution(df: DataFrame,
                    y: str = 'Extinction',
                    y2: str | None = 'VC',
                    shade: str | None = 'PM2.5',
                    day: tuple[int, int] = (6, 18),
                    ax: Axes | None = None,
                    **kwargs) -> tuple[Figure, Axes]:
    """Plot how an episode unfolds, separating daytime from night-time points.

    ``y`` is drawn on the left axis and ``y2`` (typically the ventilation
    coefficient) on a right axis, each split into day (light colour) and night
    (dark colour). A grey band behind them shades each hour by ``shade``
    (typically PM2.5), so the build-up and clean-out of the event are visible
    at a glance.

    Parameters
    ----------
    df : DataFrame
        Time-indexed data for the event window (hourly works best).
    y : str, default 'Extinction'
        Left-axis column.
    y2 : str or None, default 'VC'
        Right-axis column; ``None`` for a single axis.
    shade : str or None, default 'PM2.5'
        Column that sets the background grey level; ``None`` for no shading.
    day : (int, int), default (6, 18)
        Daytime hours as ``[start, end)``; everything else is night.
    ax : Axes, optional
        Existing axes to draw into.
    **kwargs
        ``ylim``, ``y2lim``, ``shade_max`` (value that maps to the darkest
        grey; default: the column's 99th percentile), ``tick_freq`` (default
        ``'1D'``), ``title``, ``fig_kws``.

    Returns
    -------
    fig, ax
        ``ax`` is the left axis; the right axis is ``ax.right_ax`` when ``y2``
        is given.

    Examples
    --------
    >>> from AeroViz import plot, DataBase
    >>> df = DataBase(load_data=True).loc['2021-02-01':'2021-02-07']
    >>> plot.event_evolution(df, y='Extinction', y2='VC', shade='PM2.5')
    """
    missing = [c for c in (y, y2, shade) if c is not None and c not in df.columns]
    if missing:
        raise KeyError(f"event_evolution: columns {missing} not in the DataFrame")
    if df.empty:
        raise ValueError("event_evolution: the DataFrame is empty")

    start, end = df.index[0], df.index[-1]
    hour = df.index.hour
    is_day = (hour >= day[0]) & (hour < day[1])

    fig, ax = plt.subplots(**kwargs.get('fig_kws', {})) if ax is None else (ax.get_figure(), ax)

    handles = []
    if shade is not None:
        top = kwargs.get('ylim', (None, None))[1] or df[y].max() * 1.1
        vmax = kwargs.get('shade_max', df[shade].quantile(0.99))
        ax.pcolormesh(df.index, [0, top], [df[shade].to_numpy()] * 2,
                      cmap='binary', vmin=0, vmax=vmax, shading='nearest', alpha=0.35, zorder=0)

    handles.append(ax.scatter(df.index[is_day], df.loc[is_day, y], s=25, c='#73b9ff',
                              label=f'{y} (day)', alpha=.8, zorder=2))
    handles.append(ax.scatter(df.index[~is_day], df.loc[~is_day, y], s=25, c='#00238c',
                              label=f'{y} (night)', alpha=.8, zorder=2))

    if y2 is not None:
        ax2 = ax.twinx()
        handles.append(ax2.scatter(df.index[is_day], df.loc[is_day, y2], s=25, c='#ff9797',
                                   label=f'{y2} (day)', alpha=.6, zorder=2))
        handles.append(ax2.scatter(df.index[~is_day], df.loc[~is_day, y2], s=25, c='#ff0000',
                                   label=f'{y2} (night)', alpha=.6, zorder=2))
        ax2.set(ylabel=Unit(y2), ylim=kwargs.get('y2lim', (0, None)))
        setattr(ax, 'right_ax', ax2)

    ticks = date_range(start.normalize(), end, freq=kwargs.get('tick_freq', '1D'))
    ax.set(xlabel='Date', ylabel=Unit(y), xlim=(start, end),
           ylim=kwargs.get('ylim', (0, None)),
           xticks=ticks, xticklabels=[t.strftime('%m/%d') for t in ticks])
    ax.legend(handles=handles, frameon=False, loc='upper left', ncol=2)
    ax.set_title(kwargs.get('title', f'Event evolution ({start:%Y-%m-%d} – {end:%Y-%m-%d})'))

    return fig, ax
