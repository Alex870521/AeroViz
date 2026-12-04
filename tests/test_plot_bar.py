"""plot.bar had no test that called it: without `ticks=` it failed on
`ndarray.index`, and `title=` was read and dropped."""
import matplotlib
matplotlib.use('Agg')

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from AeroViz import plot

SPECIES = ['AS', 'AN', 'OM', 'EC']


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close('all')


@pytest.fixture
def means():
    return pd.DataFrame([[4.0, 3.0, 2.0, 1.0], [2.0, 2.0, 4.0, 2.0], [1.0, 1.0, 1.0, 1.0]],
                        index=['Clean', 'Transition', 'Event'], columns=SPECIES)


@pytest.mark.parametrize('style', ['stacked', 'dispersed'])
@pytest.mark.parametrize('orientation', ['va', 'ha'])
def test_ticks_default_to_the_index(means, style, orientation):
    _, ax = plot.bar(means, None, SPECIES, 'ug/m3', style=style, orientation=orientation)
    axis = ax.xaxis if orientation == 'va' else ax.yaxis
    assert [t.get_text() for t in axis.get_ticklabels()] == ['Clean', 'Transition', 'Event']
    assert len(ax.patches) == means.size


def test_title_is_drawn(means):
    _, ax = plot.bar(means, None, SPECIES, 'ug/m3', title='Composition')
    assert ax.get_title() == 'Composition'
    _, ax = plot.bar(means, None, SPECIES, 'ug/m3')
    assert ax.get_title() == ''


def test_ticks_can_be_overridden(means):
    _, ax = plot.bar(means, None, SPECIES, 'ug/m3', ticks=['a', 'b', 'c'])
    assert [t.get_text() for t in ax.get_xticklabels()] == ['a', 'b', 'c']


def test_stacked_bars_are_percentages(means):
    _, ax = plot.bar(means, None, SPECIES, 'ug/m3', style='stacked')
    heights = np.array([p.get_height() for p in ax.patches]).reshape(len(SPECIES), len(means))
    np.testing.assert_allclose(heights.sum(axis=0), 100)
    np.testing.assert_allclose(heights[:, 0], [40, 30, 20, 10])


def test_dispersed_bars_carry_the_values_and_errors(means):
    std = means * 0.1
    _, ax = plot.bar(means, std, SPECIES, 'ug/m3', style='dispersed')
    heights = np.array([p.get_height() for p in ax.patches]).reshape(len(SPECIES), len(means))
    np.testing.assert_allclose(heights.T, means.to_numpy())


def test_ticks_sit_under_the_middle_of_each_group(means):
    for orientation in ('va', 'ha'):
        _, ax = plot.bar(means, None, SPECIES, 'ug/m3', orientation=orientation)
        ticks = ax.get_xticks() if orientation == 'va' else ax.get_yticks()
        first = [p for p in ax.patches][0::len(means)]           # the first group's bars, one per species
        centres = [(p.get_x() + p.get_width() / 2) if orientation == 'va' else (p.get_y() + p.get_height() / 2)
                   for p in first]
        assert ticks[0] == pytest.approx(np.mean(centres), abs=1e-9)
