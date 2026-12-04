"""Regression tests for plotting helpers that previously crashed.

Covers:
- box() with a categorical (string) x-axis and with non-integer numeric bins
- Unit() escaping '%' so $...$ mathtext parses (and not spamming stdout)
"""
import matplotlib

matplotlib.use('Agg')  # headless: no display needed for these tests

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import pytest


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close('all')


# --------------------------------------------------------------------------- #
# box()
# --------------------------------------------------------------------------- #
@pytest.fixture
def categorical_df():
    rng = np.random.default_rng(0)
    return pd.DataFrame({
        'season': ['DJF', 'MAM', 'JJA', 'SON'] * 12,
        'BC': rng.random(48),
    })


@pytest.fixture
def numeric_df():
    rng = np.random.default_rng(1)
    return pd.DataFrame({
        'PM': rng.uniform(0, 10, 300),
        'BC': rng.random(300),
    })


def test_box_categorical_string_x(categorical_df):
    """A string x-axis is grouped per category instead of crashing on pd.cut."""
    from AeroViz.plot import box
    fig, ax = box(categorical_df, x='season', y='BC')
    # one box per unique category
    assert len(ax.get_xticks()) == categorical_df['season'].nunique()


def test_box_noninteger_bins(numeric_df):
    """Float-width bins must not collide (previously np.round'd the edges)."""
    from AeroViz.plot import box
    fig, ax = box(numeric_df, x='PM', y='BC', x_bins=np.arange(0.5, 10.5, 1.0))
    assert ax is not None


def test_box_numeric_without_bins_is_categorical(numeric_df):
    """Numeric x with no x_bins falls back to per-value categories (no crash)."""
    from AeroViz.plot import box
    small = numeric_df.assign(PM=numeric_df['PM'].round())  # few distinct values
    fig, ax = box(small, x='PM', y='BC')
    assert ax is not None


# --------------------------------------------------------------------------- #
# Unit()
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize('label', ['%', 'OM_mass_ratio', 'BC', 'PM25'])
def test_unit_renders_without_parse_error(label):
    """Unit() output must be valid mathtext (a bare '%' used to break parsing)."""
    from AeroViz.plot.utils._unit import Unit
    fig, ax = plt.subplots()
    ax.set_ylabel(Unit(label))
    fig.canvas.draw()  # forces mathtext parsing; raised ValueError before the fix


def test_unit_escapes_percent():
    from AeroViz.plot.utils._unit import Unit
    assert Unit('%') == r'$\%$'


def test_unit_unknown_label_is_quiet(capsys):
    """An unlisted label is a normal fallback, not a console warning."""
    from AeroViz.plot.utils._unit import Unit
    Unit('some_unlisted_label')
    assert capsys.readouterr().out == ''


# --- found while removing the mypy exemption list ----------------------------

def test_timeseries_stacked_without_ax():
    """It ended with `ax.figure` on the `ax=None` default and raised every time."""
    from AeroViz.plot import timeseries_stacked
    from AeroViz.plot.utils import Color

    species = [f's{i}' for i in range(len(Color.colors1))]
    idx = pd.date_range('2024-01-01', periods=72, freq='h')
    df = pd.DataFrame(np.random.default_rng(0).uniform(1, 5, (len(idx), len(species))),
                      index=idx, columns=species)

    fig, ax = timeseries_stacked(df, y=species[0], yi=species, label=species, plot_type='absolute')
    assert ax.figure is fig and len(ax.patches) > 0


def test_pie_keeps_its_return_shape():
    from AeroViz.plot import pie

    data = pd.DataFrame({'A': [1.0, 2.0], 'B': [3.0, 1.0]}, index=['Clean', 'Event'])
    _, axes = pie(data, labels=['A', 'B'], unit='PM25', style='pie')
    assert len(axes) == 2
    with pytest.raises(ValueError, match='title'):
        pie(data, labels=['A', 'B'], unit='PM25', style='pie', title=['only one'])


def test_plot_dist_std_needs_data_std():
    from AeroViz.plot.distribution.distribution import plot_dist

    data = pd.DataFrame(np.ones((3, 4)), index=['Clean', 'Transition', 'Event'], columns=[10., 50., 100., 500.])
    with pytest.raises(ValueError, match='data_std'):
        plot_dist(data, additional='Std')


def test_multiple_regression_without_column_names(capsys):
    """`columns=None` is the documented default; it used to fail in zip(..., None)."""
    from AeroViz.plot.utils.sklearn_utils import linear_regression_base

    rng = np.random.default_rng(1)
    x = rng.uniform(0, 1, (50, 2))
    y = (2 * x[:, [0]] + 3 * x[:, [1]])
    text, y_predict, coef = linear_regression_base(x, y)
    assert 'x1' in text and 'x2' in text
    np.testing.assert_allclose(coef, [2, 3], atol=1e-2)


def test_data_table_defaults(capsys):
    """`items=None` / `times=None` are the defaults and used to raise in map(Timestamp, None)."""
    from AeroViz.tools.dataprinter import data_table

    idx = pd.date_range('2024-03-01', '2024-05-31', freq='D')
    df = pd.DataFrame({'NO': 1.0, 'NO2': 2.0, 'NOx': 3.0}, index=idx)
    data_table(df)
    out = capsys.readouterr().out
    assert 'Before 2024-03-21' in out and 'After 2024-04-30' in out


def test_linear_regression_through_origin(capsys):
    """`fit_intercept=False` built np.poly1d([slope, 'None']) and raised."""
    from AeroViz.plot import linear_regression

    x = np.linspace(1, 10, 30)
    df = pd.DataFrame({'x': x, 'y': 2.5 * x})
    fig, ax = linear_regression(df, x='x', y='y', fit_intercept=False)
    text = ax.get_legend().get_texts()[0].get_text()
    assert '2.5 x' in text and 'None' not in text
    assert 'None' in capsys.readouterr().out          # the printed table still says there is no intercept
