"""Group a time-indexed frame and summarise each group: `group_stats`."""
import warnings
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd
from pandas import DataFrame, DatetimeIndex, Series

#: Groupings `group_stats` can derive itself when ``by`` is not a column.
LABELS = ('Hour', 'Diurnal', 'State', 'Season', 'Season_State')

_SEASON_ORDER = ('DJF', 'MAM', 'JJA', 'SON')
_SEASON_OF_MONTH = {12: 'DJF', 1: 'DJF', 2: 'DJF', 3: 'MAM', 4: 'MAM', 5: 'MAM',
                    6: 'JJA', 7: 'JJA', 8: 'JJA', 9: 'SON', 10: 'SON', 11: 'SON'}

# The four periods `DataClassifier` had built in. Kept so the deprecated name
# goes on returning what it returned.
_LEGACY_SEASONS = {'2020-Summer': ('2020-09-04', '2020-09-21 23:00'),
                   '2020-Autumn': ('2020-09-22', '2020-12-29 23:00'),
                   '2020-Winter': ('2020-12-30', '2021-03-25 23:00'),
                   '2021-Spring': ('2021-03-26', '2021-05-06 23:00')}

Seasons = Mapping[str, tuple[Any, Any]]


def _time_index(frame: DataFrame, label: str) -> DatetimeIndex:
    if not isinstance(frame.index, DatetimeIndex):
        raise TypeError(f"group_stats: by='{label}' is worked out from the time index, "
                        f"but the index is {type(frame.index).__name__}, not a DatetimeIndex")
    return frame.index


def _season(index: DatetimeIndex, seasons: Seasons | None) -> Series:
    """Season of each timestamp: by month, or from the caller's own periods."""
    if seasons is None:
        month_season = Series(index.month, index=index).map(_SEASON_OF_MONTH)
        return month_season.astype(pd.CategoricalDtype(_SEASON_ORDER, ordered=True)).cat.remove_unused_categories()

    season = Series(None, index=index, dtype=object)
    for name, (start, end) in seasons.items():
        season[(index >= pd.Timestamp(start)) & (index <= pd.Timestamp(end))] = name
    return season.astype(pd.CategoricalDtype(list(seasons), ordered=True))


def _state(values: Series, bounds: tuple[float, float], within: Series | None = None) -> Series:
    """Clean / Transition / Event from two quantiles of ``values``.

    ``within`` makes the quantiles those of each row's own group (season).
    A row whose value is missing gets no state.
    """
    low_q, high_q = bounds
    if within is None:
        low, high = values.quantile(low_q), values.quantile(high_q)
        known = values.notna()
    else:
        grouped = values.groupby(within, observed=True)
        low, high = grouped.transform('quantile', low_q), grouped.transform('quantile', high_q)
        known = values.notna() & low.notna()

    state = Series(np.select([values >= high, values < low], ['Event', 'Clean'], default='Transition'),
                   index=values.index, dtype=object)
    return state.where(known)


def _label(frame: DataFrame, label: str, state_column: str, state_bounds: tuple[float, float],
           seasons: Seasons | None) -> Series:
    """One of `LABELS`, worked out from ``frame``."""
    if label in ('State', 'Season_State'):
        if state_column not in frame.columns:
            raise KeyError(f"group_stats: by='{label}' is decided from the '{state_column}' column, which the "
                           f"frame does not have. Pass a frame that has it as support=, or name another "
                           f"column with state_column=")
        low_q, high_q = state_bounds
        if not 0 <= low_q <= high_q <= 1:
            raise ValueError(f"group_stats: state_bounds must be two quantiles with 0 <= low <= high <= 1, "
                             f"got {state_bounds!r}")
        values = pd.to_numeric(frame[state_column], errors='coerce')
        within = _season(_time_index(frame, label), seasons) if label == 'Season_State' else None
        return _state(values, (low_q, high_q), within)

    index = _time_index(frame, label)
    if label == 'Hour':
        return Series(index.hour, index=index)
    if label == 'Diurnal':
        return Series(np.where((index.hour >= 7) & (index.hour <= 18), 'Day', 'Night'), index=index)
    return _season(index, seasons)


def group_stats(df: DataFrame,
                by: str,
                *,
                support: DataFrame | None = None,
                bins: int | Sequence[float] | None = None,
                quantiles: int | Sequence[float] | None = None,
                labels: Sequence | None = None,
                state_column: str = 'Extinction',
                state_bounds: tuple[float, float] = (0.2, 0.8),
                seasons: Seasons | None = None,
                ) -> tuple[DataFrame, DataFrame]:
    """Mean and standard deviation of every numeric column, per group.

    Parameters
    ----------
    df : DataFrame
        The data to summarise. It is not modified.
    by : str
        What to group on: a column of ``df`` (or of ``support``), or one of
        the built-in groupings, which are worked out for you:

        - ``'Hour'``: hour of day, 0 to 23.
        - ``'Diurnal'``: ``'Day'`` (07:00 to 18:59) or ``'Night'``.
        - ``'Season'``: ``'DJF'``, ``'MAM'``, ``'JJA'``, ``'SON'`` by month,
          or your own periods (``seasons``).
        - ``'State'``: ``'Clean'``, ``'Transition'``, ``'Event'`` from two
          quantiles of ``state_column`` over the whole record.
        - ``'Season_State'``: the same three states, with the quantiles taken
          within each season.

        A column of that name in ``df`` takes precedence over the built-in.
    support : DataFrame, optional
        Where to look for ``by``, or for what a built-in grouping needs, when
        ``df`` is only the columns to summarise. Same index as ``df``.
    bins : int or sequence of float, optional
        Cut a numeric ``by`` into intervals (``pandas.cut``). With bin edges
        and no ``labels``, each group is named by the middle of its bin.
    quantiles : int or sequence of float, optional
        Cut a numeric ``by`` into quantile groups (``pandas.qcut``).
    labels : sequence, optional
        Names for the ``bins`` / ``quantiles`` groups.
    state_column : str, default 'Extinction'
        The column ``'State'`` and ``'Season_State'`` are decided from.
    state_bounds : (float, float), default (0.2, 0.8)
        Below the first quantile is Clean, at or above the second is Event,
        in between is Transition.
    seasons : mapping of str to (start, end), optional
        Your own seasons: name to first and last timestamp, both included,
        e.g. ``{'Dry': ('2021-10-01', '2022-03-31 23:00')}``. Rows in none of
        them are left out of the groups.

    Returns
    -------
    mean, std : DataFrame
        One row per group, then a ``'Total'`` row over all of ``df``.

    Raises
    ------
    KeyError
        ``by`` is neither a column nor a built-in grouping, or the column a
        state is decided from is missing.
    TypeError
        A time-based grouping was asked of a frame without a time index.

    Examples
    --------
    >>> from AeroViz import load_demo, group_stats
    >>> df = load_demo()
    >>> mean, std = group_stats(df[['AS', 'AN', 'EC']], 'State', support=df)
    >>> mean, std = group_stats(df, 'WS', bins=[0, 2, 4, 6, 10])
    >>> mean, std = group_stats(df, 'PM2.5', quantiles=4, labels=['Q1', 'Q2', 'Q3', 'Q4'])
    """
    if bins is not None and quantiles is not None:
        raise ValueError("group_stats: give bins or quantiles, not both")

    if by in df.columns:
        key = df[by]
    elif support is not None and by in support.columns:
        key = support[by]
    elif by in LABELS:
        key = _label(df if support is None else support, by, state_column, state_bounds, seasons)
    else:
        where = 'df' if support is None else 'df or support'
        raise KeyError(f"group_stats: '{by}' is not a column of {where}, nor a built-in grouping {LABELS}")
    if not key.index.equals(df.index):
        key = key.reindex(df.index)

    frame = df if by in df.columns else pd.concat([df, key.rename(by)], axis=1)

    if bins is not None:
        if labels is None and not np.isscalar(bins):
            edges = np.asarray(bins, dtype=float)
            labels = (edges[:-1] + edges[1:]) / 2
        grouped = frame.groupby(pd.cut(key, bins, labels=labels).rename(f'{by}_cut'), observed=False)
    elif quantiles is not None:
        grouped = frame.groupby(pd.qcut(key, q=quantiles, labels=labels).rename(f'{by}_qcut'), observed=False)
    else:
        grouped = frame.groupby(by, observed=False)

    mean, std = grouped.mean(numeric_only=True), grouped.std(numeric_only=True)
    mean.loc['Total'] = frame.mean(numeric_only=True)
    std.loc['Total'] = frame.std(numeric_only=True)
    return mean, std


class DataClassifier:
    """Deprecated: use `group_stats`.

    ``DataClassifier(df, by, df_support, cut_bins, qcut, labels)`` is
    ``group_stats(df, by, support=df_support, bins=cut_bins, quantiles=qcut,
    labels=labels)``. Under this name ``by='Season'`` keeps the four periods
    of 2020-2021 it always had; `group_stats` goes by month instead. Removed
    in 0.8.0.
    """

    def __new__(cls,  # type: ignore[misc]  # a factory: returns (mean, std), not an instance
                df: DataFrame,
                by: str,
                df_support: DataFrame | Series | None = None,
                cut_bins: Sequence[float] | None = None,
                qcut: int | None = None,
                labels: Sequence | None = None,
                ) -> tuple[DataFrame, DataFrame]:
        warnings.warn("DataClassifier is deprecated and will be removed in 0.8.0; use "
                      "group_stats(df, by, support=..., bins=..., quantiles=...) instead.",
                      DeprecationWarning, stacklevel=2)
        if isinstance(df_support, Series):
            df_support = df_support.to_frame()
        return group_stats(df, by, support=df_support, bins=cut_bins, quantiles=qcut, labels=labels,
                           seasons=_LEGACY_SEASONS)
