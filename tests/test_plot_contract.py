"""Every plot function follows the same contract:

* it leaves the caller's ``matplotlib.rcParams`` exactly as they were;
* it never calls ``plt.show()`` itself (``show=True`` asks for it);
* it can draw into an axes the caller supplies (``ax=``), or a figure /
  subfigure for the multi-panel templates (``fig=``), and returns those.
"""
import warnings

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pytest

from AeroViz import plot, DataBase
from AeroViz.tools import DataClassifier

windrose = pytest.importorskip('windrose')


@pytest.fixture(scope='module')
def demo():
    return DataBase(load_data=True)


@pytest.fixture(scope='module')
def psd():
    return DataBase(load_PSD=True)


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close('all')


@pytest.fixture
def no_show(monkeypatch):
    calls = []
    monkeypatch.setattr(plt, 'show', lambda *a, **k: calls.append(1))
    return calls


def _state_mean(demo, cols):
    return DataClassifier(demo[cols], by='State', df_support=demo)[0]


# name -> (callable, args builder(demo, psd), kwargs, axes kind or None)
CASES = {
    'scatter': (lambda d, p: plot.scatter(d, x='PM2.5', y='Extinction', **_k), None),
    'linear_regression': (lambda d, p: plot.linear_regression(d, x='PM2.5', y='Extinction', **_k), None),
    'box': (lambda d, p: plot.box(d, x='WS', y='PM2.5', x_bins=[0, 2, 4, 6], **_k), None),
    'violin': (lambda d, p: plot.violin(d[['AS', 'AN', 'EC']], unit='PM25', **_k), None),
    'donuts': (lambda d, p: plot.donuts(_state_mean(d, ['AS', 'AN', 'EC']), labels=['AS', 'AN', 'EC'],
                                        unit='PM25', **_k), None),
    'timeseries': (lambda d, p: plot.timeseries(d.iloc[:200], y='PM2.5', **_k), None),
    'diurnal_pattern': (lambda d, p: plot.diurnal_pattern(d, y='PM2.5', **_k), None),
    'corr_matrix': (lambda d, p: plot.corr_matrix(d[['PM2.5', 'AS', 'AN', 'EC']], **_k), None),
    'contour': (lambda d, p: plot.contour(d[['PM2.5', 'gRH', 'Extinction']], **_k), None),
    'ammonium_rich': (lambda d, p: plot.ammonium_rich(d, **_k), None),
    'event_evolution': (lambda d, p: plot.event_evolution(d.iloc[:72], **_k), None),
    'chemical_enhancement': (lambda d, p: plot.chemical_enhancement(_state_mean(d, ['AS', 'AN', 'ALWC']), **_k), None),
    'psd_timeseries': (lambda d, p: plot.distribution.psd_timeseries(p.iloc[:100], unit='Number', **_k), None),
    'heatmap': (lambda d, p: plot.distribution.heatmap(p.iloc[:100], unit='Number', **_k), None),
    'three_dimension': (lambda d, p: plot.distribution.three_dimension(p.iloc[:20], unit='Number', **_k), '3d'),
    'log_probability': (lambda d, p: plot.distribution.log_probability(p, **_k), None),
    'wind_rose': (lambda d, p: plot.meteorology.wind_rose(d, 'WS', 'WD', typ='bar', **_k), 'windrose'),
    'CBPF': (lambda d, p: plot.meteorology.CBPF(d, 'WS', 'WD', val='PM2.5', **_k), None),
    'mie_efficiency': (lambda d, p: plot.optical.mie_efficiency('AS', **_k), None),
    'scattering_phase': (lambda d, p: plot.optical.scattering_phase(**_k), 'polar'),
    'response_surface': (lambda d, p: plot.optical.response_surface(num=4, **_k), '3d'),
    'fRH_curves': (lambda d, p: plot.optical.fRH_curves(**_k), None),
}
_k = {}   # filled per test; the lambdas read it at call time


def _call(name, demo, psd, **kwargs):
    _k.clear()
    _k.update(kwargs)
    try:
        return CASES[name][0](demo, psd)
    finally:
        _k.clear()


@pytest.mark.parametrize('name', sorted(CASES))
def test_leaves_rcparams_and_does_not_show(name, demo, psd, no_show):
    before = dict(matplotlib.rcParams)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        fig, ax = _call(name, demo, psd)
    changed = {k for k in before if before[k] != matplotlib.rcParams[k]}
    assert not changed, f'{name} changed rcParams {changed}'
    assert no_show == [], f'{name} called plt.show()'
    assert isinstance(fig, matplotlib.figure.Figure)


@pytest.mark.parametrize('name', sorted(CASES))
def test_draws_into_given_axes(name, demo, psd, no_show):
    projection = CASES[name][1]
    fig = plt.figure()
    plt.figure()                                  # make another figure current
    ax = fig.add_subplot(1, 2, 2, projection=projection)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        out_fig, out_ax = _call(name, demo, psd, ax=ax)
    assert out_ax is ax
    assert out_fig is fig
    assert ax.has_data() or ax.collections or ax.patches or ax.images, f'{name} drew nothing into ax'


@pytest.mark.parametrize('name', sorted(n for n, (_, proj) in CASES.items() if proj))
def test_wrong_projection_is_a_clear_error(name, demo, psd):
    ax = plt.figure().add_subplot()
    with pytest.raises(ValueError, match='projection'):
        _call(name, demo, psd, ax=ax)


def test_show_true_shows_once(demo, no_show):
    plot.scatter(demo, x='PM2.5', y='Extinction', show=True)
    assert no_show == [1]


def test_own_figure_keeps_style_after_the_call(demo, tmp_path):
    fig, ax = plot.scatter(demo, x='PM2.5', y='Extinction')
    fig.canvas.draw()                             # drawn outside the style context
    from AeroViz.plot.utils.plt_utils import _serif
    assert ax.get_xticklabels()[0].get_fontname() == _serif()
    assert ax.xaxis.label.get_weight() == 'bold'
    from PIL import Image
    fig.savefig(tmp_path / 'x.png')
    assert round(Image.open(tmp_path / 'x.png').info['dpi'][0]) == 600


@pytest.mark.parametrize('call', [
    lambda f: plot.optical.mie_contribution(fig=f),
    lambda f: plot.optical.imaginary_index_effect(fig=f),
    lambda f: plot.optical.refractive_index_map(dp=[550], num=5, fig=f),
], ids=['mie_contribution', 'imaginary_index_effect', 'refractive_index_map'])
def test_templates_fill_a_subfigure(call):
    fig = plt.figure()
    left, right = fig.subfigures(1, 2)
    out_fig, axes = call(right)
    assert out_fig is right
    assert all(a.get_figure(root=True) is fig and a.get_figure(root=False) is right for a in np.ravel(axes))
    assert not left.axes


def test_timeseries_template_fill_a_subfigure(demo):
    fig = plt.figure()
    sub = fig.subfigures(1, 1)
    out, axes = plot.timeseries_template(demo.loc['2021-02-01':'2021-02-05'], fig=sub)
    assert out is sub and len(axes) == 5


def test_old_names_still_work():
    assert plot.optical.Q_plot is plot.optical.mie_efficiency
    assert plot.optical.RI_couple is plot.optical.imaginary_index_effect
    assert plot.optical.RRI_2D is plot.optical.refractive_index_map
    assert plot.distribution.heatmap_tms is plot.distribution.psd_timeseries


def test_renamed_keywords_warn(demo, psd):
    mean = _state_mean(demo, ['AS', 'AN', 'EC'])
    with pytest.warns(DeprecationWarning, match='data_set'):
        plot.donuts(data_set=mean, labels=['AS', 'AN', 'EC'], unit='PM25')
    with pytest.warns(DeprecationWarning, match='data='):
        plot.distribution.psd_timeseries(data=psd.iloc[:50], unit='Number')
    with pytest.warns(DeprecationWarning):
        plot.cross_corr_matrix(data1=demo[['AS', 'AN']], data2=demo[['PM2.5']])
    with pytest.raises(TypeError, match='both'):
        plot.corr_matrix(df=demo[['AS', 'AN']], data=demo[['AS', 'AN']])


def test_savefig_keyword_still_saves_with_warning(demo, tmp_path):
    out = tmp_path / 'k.png'
    with pytest.warns(DeprecationWarning, match='fig.savefig'):
        plot.koschmieder(demo, vis='VC', ext=['Extinction'], savefig=out)
    assert out.exists()


def test_cross_corr_matrix_axis_titles_are_the_callers(demo):
    """The two axes used to be titled with fixed station codes."""
    a, b = demo[['AS', 'AN']], demo[['PM2.5']]
    _, ax = plot.cross_corr_matrix(a, b)
    assert (ax.get_xlabel(), ax.get_ylabel()) == ('', '')
    _, ax = plot.cross_corr_matrix(a, b, xlabel='Site A', ylabel='Site B')
    assert (ax.get_xlabel(), ax.get_ylabel()) == ('Site A', 'Site B')


def test_every_unit_label_renders(no_show):
    """A label matplotlib cannot parse fails only when the figure is drawn.
    `RH` did: its entry escaped the percent sign and the lookup escaped it again."""
    import json
    from pathlib import Path

    from matplotlib.mathtext import MathTextParser

    from AeroViz.plot.utils import Unit

    names = json.loads((Path(plot.__file__).parent / 'utils' / 'units.json').read_text(encoding='utf-8'))
    parser = MathTextParser('agg')
    for name in list(names) + ['%', r'already \% escaped']:
        parser.parse(Unit(name))
