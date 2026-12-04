"""CBPF: the numbers behind the picture.

A source to the north-east (high values only when the wind comes from there)
must show up as a high probability there and a low one elsewhere, and wind
conditions that never occurred must be blank rather than coloured as zero."""
import matplotlib
matplotlib.use('Agg')

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from AeroViz import plot


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close('all')


@pytest.fixture
def wind():
    rng = np.random.default_rng(0)
    n = 4000
    wd = np.concatenate([rng.uniform(20, 70, n // 2), rng.uniform(200, 250, n // 2)])   # NE and SW only
    ws = rng.uniform(0.5, 4, n)
    pm = np.where(wd < 180, rng.uniform(40, 60, n), rng.uniform(5, 15, n))              # NE is the source
    return pd.DataFrame({'WS': ws, 'WD': wd, 'PM2.5': pm})


def _grid(ax):
    """Cell values and cell-centre coordinates of the drawn mesh."""
    mesh = ax.collections[0]
    values = np.ma.filled(mesh.get_array().astype(float), np.nan)
    corners = mesh.get_coordinates()                      # (ny + 1, nx + 1, 2)
    centres = (corners[:-1, :-1] + corners[1:, 1:]) / 2
    return values.reshape(centres.shape[:2]), centres[..., 0], centres[..., 1]


def test_source_direction_stands_out(wind):
    _, ax = plot.meteorology.CBPF(wind, 'WS', 'WD', val='PM2.5', percentile=75)
    values, x, y = _grid(ax)

    north_east = (x > 0.8) & (y > 0.8)
    south_west = (x < -0.8) & (y < -0.8)
    assert np.nanmin(values[north_east]) > 0.3            # half the NE samples are above the 75th
    assert np.nanmax(values[south_west]) < 0.05
    assert np.nanmax(values) <= 1 + 1e-9 and np.nanmin(values) >= 0


def test_unsampled_wind_is_blank_not_zero(wind):
    _, ax = plot.meteorology.CBPF(wind, 'WS', 'WD', val='PM2.5', percentile=75)
    values, x, y = _grid(ax)
    north_west = (x < -1.5) & (y > 1.5)                   # the wind never came from here
    assert north_west.any() and np.isnan(values[north_west]).all()


def test_joint_frequency_sums_to_one_over_the_data(wind):
    _, ax = plot.meteorology.CBPF(wind, 'WS', 'WD', val='PM2.5', min_count=0)
    values, _, _ = _grid(ax)
    assert np.nansum(values) == pytest.approx(1, abs=0.02)   # smoothing loses a little at the edge


def test_percentile_range(wind):
    _, ax = plot.meteorology.CBPF(wind, 'WS', 'WD', val='PM2.5', percentile=[0, 25])
    values, x, y = _grid(ax)
    assert np.nanmax(values[(x > 0.8) & (y > 0.8)]) < 0.05   # the clean quarter is all SW
    assert np.nanmin(values[(x < -0.8) & (y < -0.8)]) > 0.3


def test_caption_can_be_set_or_removed(wind):
    texts = lambda ax: [t.get_text() for t in ax.texts]
    _, ax = plot.meteorology.CBPF(wind, 'WS', 'WD', val='PM2.5', percentile=75)
    assert any('CPF' in t for t in texts(ax))
    _, ax = plot.meteorology.CBPF(wind, 'WS', 'WD', val='PM2.5', percentile=75, bottom_text='my caption')
    assert 'my caption' in texts(ax) and not any('CPF' in t for t in texts(ax))
    _, ax = plot.meteorology.CBPF(wind, 'WS', 'WD', val='PM2.5', percentile=75, bottom_text=False)
    assert not any('CPF' in t for t in texts(ax))


def test_wind_only_plot_needs_no_pollutant(wind):
    _, ax = plot.meteorology.CBPF(wind, 'WS', 'WD')
    values, _, _ = _grid(ax)
    assert np.isfinite(values).any()


def test_percentile_without_val_is_refused(wind):
    with pytest.raises(ValueError, match='percentile needs val'):
        plot.meteorology.CBPF(wind, 'WS', 'WD', percentile=75)


@pytest.mark.parametrize('bad', [120, [10, 50, 90], [-5, 50]])
def test_bad_percentile(wind, bad):
    with pytest.raises(ValueError, match='between 0 and 100'):
        plot.meteorology.CBPF(wind, 'WS', 'WD', val='PM2.5', percentile=bad)


def test_one_stray_sample_is_not_a_hot_spot(wind):
    stray = pd.DataFrame({'WS': [3.5], 'WD': [315.0], 'PM2.5': [500.0]})   # lone NW reading, very high
    _, ax = plot.meteorology.CBPF(pd.concat([wind, stray], ignore_index=True), 'WS', 'WD',
                                  val='PM2.5', percentile=75)
    values, x, y = _grid(ax)
    assert np.isnan(values[(x < -2) & (y > 2)]).all()
