"""Refractive-index retrieval: recovers a known index from synthetic optics,
and its shared Mie tables give what a direct Mie call gives."""
import time

import numpy as np
import pandas as pd
import pytest

from AeroViz import retrieve_ri
from AeroViz.dataProcess.Optical._retrieve_RI import _cross_section_table, grid_search_RI
from AeroViz.dataProcess.Optical.mie import Mie_PESD

pytestmark = [pytest.mark.dataprocess, pytest.mark.optical]

DP = np.geomspace(12, 2400, 60)
DLOGDP = float(np.diff(np.log10(DP)).mean())


def _psd(total, gmd=180.0, gsd=1.7):
    return total / (np.sqrt(2 * np.pi) * np.log10(gsd)) * np.exp(
        -(np.log10(DP) - np.log10(gmd)) ** 2 / (2 * np.log10(gsd) ** 2))


def _forward(m, ndp):
    ext, sca, abs_ = Mie_PESD(m, 550, DP, ndp)
    return ext.sum() * DLOGDP, sca.sum() * DLOGDP, abs_.sum() * DLOGDP


def test_table_matches_direct_mie():
    n_array, k_array = np.array([1.40, 1.55]), np.array([0.0, 0.03, 0.2])
    ext_table, sca_table = _cross_section_table(n_array, k_array, 550, DP)
    assert ext_table.shape == (6, len(DP))

    ndp = _psd(5000)
    for i, n in enumerate(n_array):
        for j, k in enumerate(k_array):
            ext, sca, _ = _forward(complex(n, k), ndp)
            row = i * len(k_array) + j          # n-major order
            np.testing.assert_allclose(ext_table[row] @ ndp * DLOGDP, ext, rtol=1e-10)
            np.testing.assert_allclose(sca_table[row] @ ndp * DLOGDP, sca, rtol=1e-10)


@pytest.mark.parametrize('truth', [1.50 + 0.02j, 1.42 + 0.10j, 1.56 + 0.0j])
def test_grid_search_recovers_known_index(truth):
    ndp = _psd(8000)
    ext, sca, abs_ = _forward(truth, ndp)
    n, k = grid_search_RI(ext, sca, abs_, DP, ndp, dlogdp=DLOGDP)
    # the fine grid steps are 0.001 in n and 0.002 in k
    assert n == pytest.approx(truth.real, abs=0.002)
    assert k == pytest.approx(truth.imag, abs=0.004)


def test_time_series_shares_tables_and_keeps_the_index():
    index = pd.date_range('2024-01-01', periods=30, freq='h')
    truths = [complex(1.45 + 0.004 * (i % 5), 0.01 * (i % 4)) for i in range(30)]
    psd = pd.DataFrame([_psd(3000 + 200 * i) for i in range(30)], index=index, columns=DP)
    optical = pd.DataFrame([_forward(m, row) for m, row in zip(truths, psd.values)],
                           index=index, columns=['Extinction', 'Scattering', 'Absorption'])
    optical.iloc[3] = np.nan                     # a gap stays a gap

    start = time.perf_counter()
    out = retrieve_ri(optical, psd, dlogdp=DLOGDP)
    elapsed = time.perf_counter() - start

    assert list(out.columns) == ['re_real', 're_imaginary']
    assert out.index.equals(index)
    assert out.iloc[3].isna().all()
    ok = out.drop(index[3])
    expected = [m for i, m in enumerate(truths) if i != 3]
    np.testing.assert_allclose(ok['re_real'], [m.real for m in expected], atol=0.002)
    np.testing.assert_allclose(ok['re_imaginary'], [m.imag for m in expected], atol=0.004)
    # One Mie evaluation per grid point per row used to take minutes per row.
    assert elapsed < 60


def test_missing_optical_column_is_named():
    psd = pd.DataFrame([_psd(3000)], columns=DP)
    with pytest.raises(ValueError, match='Absorption'):
        retrieve_ri(pd.DataFrame({'Extinction': [50.0], 'Scattering': [45.0]}), psd)


def test_warns_when_inputs_disagree():
    """A PSD that out-scatters the measurement at every index pins the search
    to n = 1.33; that is an input mismatch (ambient PSD vs dried optics, say),
    not a refractive index, and the caller is told."""
    index = pd.date_range('2024-01-01', periods=6, freq='h')
    psd = pd.DataFrame([_psd(8000)] * 6, index=index, columns=DP)
    ext, sca, abs_ = _forward(1.50 + 0.02j, _psd(8000))
    optical = pd.DataFrame({'Extinction': ext / 3, 'Scattering': sca / 3, 'Absorption': abs_ / 3}, index=index)
    with pytest.warns(UserWarning, match='lower bound of the search'):
        out = retrieve_ri(optical, psd, dlogdp=DLOGDP)
    assert (out['re_real'] == 1.33).all()
