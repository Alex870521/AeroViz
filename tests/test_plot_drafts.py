"""Plots promoted from drafts: probability scale, log_probability,
event_evolution, chemical_enhancement, fRH_curves."""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from AeroViz import plot
from AeroViz.plot.distribution import cumulative_fraction, log_probability


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close('all')


def _lognormal(cmd=100.0, gsd=1.8):
    dp = np.logspace(0, 4, 200)
    dndlogdp = np.exp(-(np.log10(dp / cmd)) ** 2 / (2 * np.log10(gsd) ** 2))
    return pd.Series(dndlogdp, index=dp)


# ── probability scale ──
def test_probability_scale_is_registered_and_probit():
    fig, ax = plt.subplots()
    ax.set_xscale('probability')
    tr = ax.xaxis.get_transform()
    assert tr.transform([0.5])[0] == pytest.approx(0)
    assert tr.transform([0.8413])[0] == pytest.approx(norm.ppf(0.8413))
    assert tr.inverted().transform(tr.transform([0.2]))[0] == pytest.approx(0.2)
    ax.set_xscale('ppf')   # legacy alias


# ── log_probability ──
def test_cumulative_fraction_monotonic_and_bounded():
    cum = cumulative_fraction(_lognormal())
    assert cum.is_monotonic_increasing
    assert 0 < cum.iloc[0] and cum.iloc[-1] < 1


@pytest.mark.parametrize('weighting,expected', [
    ('number', 100.0),
    # Hatch–Choate: VMD = CMD · exp(3 ln²σg)
    ('volume', 100.0 * np.exp(3 * np.log(1.8) ** 2)),
])
def test_log_probability_median_and_gsd(weighting, expected):
    fig, ax = log_probability(_lognormal(), weighting=weighting)
    label = ax.get_legend().get_texts()[0].get_text()
    median = float(label.split('= ')[1].split(' ')[0])
    gsd = float(label.split('GSD = ')[1])
    assert median == pytest.approx(expected, rel=0.01)
    assert gsd == pytest.approx(1.8, abs=0.02)
    assert ax.get_xscale() == 'probability' and ax.get_yscale() == 'log'


def test_log_probability_accepts_matrix_and_rejects_bad_weighting():
    psd = pd.DataFrame([_lognormal().to_numpy()] * 3, columns=_lognormal().index)
    log_probability(psd)
    with pytest.raises(ValueError):
        cumulative_fraction(psd, weighting='mass')


# ── event_evolution ──
def _event_df():
    idx = pd.date_range('2021-02-01', periods=72, freq='1h')
    rng = np.random.default_rng(0)
    return pd.DataFrame({'Extinction': rng.uniform(50, 300, 72),
                         'VC': rng.uniform(100, 3000, 72),
                         'PM2.5': rng.uniform(5, 80, 72)}, index=idx)


def test_event_evolution_splits_day_and_night():
    df = _event_df()
    fig, ax = plot.event_evolution(df, day=(6, 18))
    n_day = ((df.index.hour >= 6) & (df.index.hour < 18)).sum()
    offsets = [c.get_offsets() for c in ax.collections if hasattr(c, 'get_offsets') and len(c.get_offsets())]
    sizes = sorted(len(o) for o in offsets)
    assert n_day in sizes and len(df) - n_day in sizes
    assert hasattr(ax, 'right_ax')


def test_event_evolution_single_axis_and_missing_column():
    df = _event_df()
    fig, ax = plot.event_evolution(df, y2=None, shade=None)
    assert not hasattr(ax, 'right_ax')
    with pytest.raises(KeyError):
        plot.event_evolution(df, y='nope')


# ── chemical_enhancement ──
def _state_means():
    idx = ['Clean', 'Event', 'Transition', 'Total']
    mean = pd.DataFrame({'AS': [2, 8, 4, 5], 'AN': [1, 9, 3, 4], 'ALWC': [10, 40, 20, 25]},
                        index=idx, dtype=float)
    return mean, mean * 0.2


def test_chemical_enhancement_orders_states_and_labels_ratios():
    mean, std = _state_means()
    fig, ax = plot.chemical_enhancement(mean, std)
    assert [t.get_text() for t in ax.get_legend().get_texts()] == ['Clean', 'Transition', 'Event']
    assert [t.get_text() for t in ax.get_xticklabels()] == ['AS', 'AN', 'ALWC']
    ratios = sorted(t.get_text() for a in (ax, ax.right_ax) for t in a.texts)
    # AS 2→4→8, AN 1→3→9, ALWC 10→20→40: two ratios per species
    assert ratios == ['2.00', '2.00', '2.00', '2.00', '3.00', '3.00']
    assert ax.get_ylim()[1] > (mean.loc['Event', 'AN'] + std.loc['Event', 'AN'])


def test_chemical_enhancement_no_secondary_and_bad_state():
    mean, _ = _state_means()
    fig, ax = plot.chemical_enhancement(mean, species=['AS', 'AN'])
    assert not hasattr(ax, 'right_ax')
    with pytest.raises(KeyError):
        plot.chemical_enhancement(mean, states=['Clean', 'Haze'])


# ── fRH_curves ──
def test_fRH_curves_all_and_subset():
    fig, ax = plot.optical.fRH_curves()
    assert len(ax.lines) == 4
    rh, f = ax.lines[0].get_data()
    assert np.all(np.diff(rh) > 0) and f.min() >= 1
    fig, ax = plot.optical.fRH_curves(['fRHSS'])
    assert len(ax.lines) == 1
    with pytest.raises(ValueError):
        plot.optical.fRH_curves(['fRHx'])
