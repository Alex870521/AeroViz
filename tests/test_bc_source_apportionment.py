"""Aethalometer-model source apportionment on synthetic two-source mixtures."""
import numpy as np
import pandas as pd
import pytest

from AeroViz import bc_source_apportionment


def _mixture(wb_share, aae_ff=1.0, aae_wb=2.0, total=20.0, wavelengths=(470, 950)):
    """Absorption at two wavelengths for a known wood-burning share at the long one."""
    short, long = wavelengths
    wb_share = np.asarray(wb_share, dtype=float)
    wb, ff = total * wb_share, total * (1 - wb_share)
    return pd.DataFrame({
        f'abs_{long}': ff + wb,
        f'abs_{short}': ff * (short / long) ** -aae_ff + wb * (short / long) ** -aae_wb,
        'eBC': (ff + wb) / 7.19,
    }, index=pd.date_range('2024-01-01', periods=wb_share.size, freq='h'))


def test_recovers_known_shares():
    shares = np.array([0.0, 0.1, 0.35, 0.8, 1.0])
    df = _mixture(shares)
    out = bc_source_apportionment(df)

    np.testing.assert_allclose(out['BB'], shares * 100, atol=1e-9)
    np.testing.assert_allclose(out['abs_wb'], 20 * shares, atol=1e-9)
    np.testing.assert_allclose(out['abs_ff'] + out['abs_wb'], df['abs_950'])
    np.testing.assert_allclose(out['eBC_ff'] + out['eBC_wb'], df['eBC'])
    np.testing.assert_allclose(out['eBC_wb'], df['eBC'] * shares, atol=1e-9)
    assert list(out.columns) == ['abs_ff', 'abs_wb', 'BB', 'eBC_ff', 'eBC_wb']


def test_other_exponents_and_wavelengths():
    shares = np.array([0.2, 0.6])
    df = _mixture(shares, aae_ff=0.9, aae_wb=1.68, wavelengths=(370, 880))
    out = bc_source_apportionment(df, wavelengths=(370, 880), aae_ff=0.9, aae_wb=1.68)
    np.testing.assert_allclose(out['BB'], shares * 100, atol=1e-9)

    # The same data read with the default exponents gives a different answer
    biased = bc_source_apportionment(df, wavelengths=(370, 880))
    assert not np.allclose(biased['BB'], shares * 100, atol=1.0)


def test_out_of_range_kept_unless_clipped():
    # A flatter spectrum than pure fossil fuel, and a steeper one than pure wood burning
    df = pd.DataFrame({'abs_470': [15.0, 100.0, 30.0], 'abs_950': [10.0, 10.0, 10.0]})

    raw = bc_source_apportionment(df)
    assert raw['BB'].iloc[0] < 0 and raw['BB'].iloc[1] > 100
    info = raw.attrs['bc_source_apportionment']
    assert (info['n_below_0'], info['n_above_100'], info['n_valid']) == (1, 1, 3)
    assert info['wavelengths'] == (470, 950) and info['clipped'] is False

    clipped = bc_source_apportionment(df, clip=True)
    assert clipped['BB'].tolist()[:2] == [0.0, 100.0]
    assert clipped['abs_wb'].tolist()[:2] == [0.0, 10.0]
    assert clipped['abs_ff'].tolist()[:2] == [10.0, 0.0]
    assert clipped['BB'].iloc[2] == pytest.approx(raw['BB'].iloc[2])
    # Counts describe the data, not the clipping
    assert clipped.attrs['bc_source_apportionment']['n_below_0'] == 1


def test_missing_and_non_positive_absorption_give_nan():
    df = pd.DataFrame({'abs_470': [30.0, np.nan, 30.0, 30.0],
                       'abs_950': [10.0, 10.0, 0.0, -2.0]})
    out = bc_source_apportionment(df)
    assert out['BB'].notna().tolist() == [True, False, False, False]
    assert np.isfinite(out.to_numpy()[0]).all()
    assert 'eBC_wb' not in out.columns


def test_ebc_column_choice():
    df = _mixture([0.5]).rename(columns={'eBC': 'BC6'})
    assert 'eBC_wb' not in bc_source_apportionment(df).columns
    out = bc_source_apportionment(df, ebc='BC6')
    assert out['eBC_wb'].iloc[0] == pytest.approx(df['BC6'].iloc[0] * 0.5)
    assert 'eBC_wb' not in bc_source_apportionment(_mixture([0.5]), ebc=None).columns


@pytest.mark.parametrize('kwargs, match', [
    ({'wavelengths': (950, 470)}, 'shorter'),
    ({'wavelengths': (470,)}, 'two numbers'),
    ({'aae_ff': 2.0, 'aae_wb': 2.0}, 'larger'),
    ({'wavelengths': (520, 950)}, 'abs_520'),
])
def test_bad_arguments(kwargs, match):
    with pytest.raises(ValueError, match=match):
        bc_source_apportionment(_mixture([0.3]), **kwargs)


def test_empty_input():
    with pytest.raises(ValueError):
        bc_source_apportionment(pd.DataFrame())
