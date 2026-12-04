"""`optical_basic`, `split_oc_ec` and `gas_extinction` take "a mass", "a
temperature", "an NO2": one variable. Each must give the same answer whether it
arrives as a Series or as a one-column DataFrame (what the docstrings used to
ask for, and what used to raise), and refuse a wider frame by name."""
import numpy as np
import pandas as pd
import pytest

from AeroViz import optical_basic, split_oc_ec, gas_extinction

pytestmark = pytest.mark.dataprocess

N = 48
INDEX = pd.date_range('2024-01-01', periods=N, freq='h')


@pytest.fixture
def optics():
    rng = np.random.default_rng(0)
    sca = pd.DataFrame({'sca_550': rng.uniform(20, 200, N), 'SAE': rng.uniform(0.5, 2, N)}, index=INDEX)
    abs_ = pd.DataFrame({'abs_550': rng.uniform(2, 30, N), 'AAE': rng.uniform(0.8, 1.6, N),
                         'eBC': rng.uniform(200, 3000, N)}, index=INDEX)
    aux = pd.DataFrame({'PM2.5': rng.uniform(5, 60, N), 'NO2': rng.uniform(2, 40, N),
                        'AT': rng.uniform(10, 35, N)}, index=INDEX)
    return sca, abs_, aux


@pytest.fixture
def lcres():
    rng = np.random.default_rng(1)
    ec = rng.uniform(0.3, 2, N)
    return pd.DataFrame({
        'OC1': 0.2, 'OC2': 0.5, 'OC3': 0.8, 'OC4': 0.4, 'PC': 0.3,
        'Thermal_OC': ec * 2 + rng.uniform(0, 2, N), 'Thermal_EC': ec,
        'Optical_OC': ec * 2.1 + rng.uniform(0, 2, N), 'Optical_EC': ec * 0.9,
        'Sample_Volume': 20.0,
    }, index=INDEX)


class TestOpticalBasic:
    def test_values(self, optics):
        sca, abs_, aux = optics
        out = optical_basic(sca, abs_, aux['PM2.5'], aux['NO2'], aux['AT'])

        np.testing.assert_allclose(out['ext'], sca['sca_550'] + abs_['abs_550'])
        np.testing.assert_allclose(out['SSA'], sca['sca_550'] / out['ext'])
        np.testing.assert_allclose(out['MSE'], sca['sca_550'] / aux['PM2.5'])
        np.testing.assert_allclose(out['MAE'], abs_['abs_550'] / aux['PM2.5'])
        np.testing.assert_allclose(out['MEE'], out['ext'] / aux['PM2.5'])
        np.testing.assert_allclose(out['eBC'], abs_['eBC'] / 1e3)
        np.testing.assert_allclose(out['abs_gas'], 0.33 * aux['NO2'])
        np.testing.assert_allclose(out['sca_gas'], 11.4 * 293 / (273.15 + aux['AT']))
        np.testing.assert_allclose(out['ext_all'], out['ext'] + out['abs_gas'] + out['sca_gas'])

    def test_frame_and_series_agree(self, optics):
        sca, abs_, aux = optics
        as_series = optical_basic(sca, abs_, aux['PM2.5'], aux['NO2'], aux['AT'])
        as_frames = optical_basic(sca, abs_, aux[['PM2.5']], aux[['NO2']], aux[['AT']])
        pd.testing.assert_frame_equal(as_series, as_frames)

    def test_optional_inputs_can_be_left_out(self, optics):
        sca, abs_, aux = optics
        assert 'MEE' not in optical_basic(sca, abs_)
        only_no2 = optical_basic(sca, abs_, df_no2=aux[['NO2']])
        np.testing.assert_allclose(only_no2['abs_gas'], 0.33 * aux['NO2'])
        only_temp = optical_basic(sca, abs_, df_temp=aux[['AT']])
        np.testing.assert_allclose(only_temp['sca_gas'], 11.4 * 293 / (273.15 + aux['AT']))

    def test_wide_mass_frame_is_refused(self, optics):
        sca, abs_, aux = optics
        with pytest.raises(ValueError, match='df_mass must hold one variable'):
            optical_basic(sca, abs_, aux[['PM2.5', 'NO2']])

    def test_missing_column_is_named(self, optics):
        sca, abs_, _ = optics
        with pytest.raises(ValueError, match='SAE'):
            optical_basic(sca.drop(columns='SAE'), abs_)


class TestGasExtinction:
    def test_frame_and_series_agree(self, optics):
        _, _, aux = optics
        pd.testing.assert_frame_equal(gas_extinction(aux['NO2'], aux['AT']),
                                      gas_extinction(aux[['NO2']], aux[['AT']]))


class TestSplitOcEc:
    def test_fixed_ratio(self, lcres):
        out = split_oc_ec(lcres, ocec_ratio=1.5)['basic']
        np.testing.assert_allclose(out['POC'], 1.5 * lcres['Thermal_EC'])
        np.testing.assert_allclose(out['SOC'], lcres['Thermal_OC'] - out['POC'])

    def test_ratio_must_be_one_number(self, lcres):
        with pytest.raises(TypeError, match='single number'):
            split_oc_ec(lcres, ocec_ratio=[1.5, 2.0])

    def test_mass_ratios(self, lcres):
        mass = pd.Series(np.linspace(10, 50, N), index=INDEX, name='PM2.5')
        out = split_oc_ec(lcres, mass, ocec_ratio=1.5)
        np.testing.assert_allclose(out['ratio']['Thermal_OC/PM'], lcres['Thermal_OC'] / mass)
        assert set(out['basic']['Thermal_OC/PM_status']) <= {'Normal', 'Warning'}

    def test_frame_and_series_agree(self, lcres):
        mass = pd.Series(np.linspace(10, 50, N), index=INDEX, name='PM2.5')
        a, b = split_oc_ec(lcres, mass, ocec_ratio=1.5), split_oc_ec(lcres, mass.to_frame(), ocec_ratio=1.5)
        pd.testing.assert_frame_equal(a['ratio'], b['ratio'])
        pd.testing.assert_frame_equal(a['basic'], b['basic'])

    def test_too_few_rows_warns_instead_of_printing(self, lcres, capsys):
        with pytest.warns(UserWarning, match='hr_lim=200'):
            out = split_oc_ec(lcres)                       # 48 rows < default 200
        assert out['basic']['OC/EC_thm'].isna().all()
        assert capsys.readouterr().out == ''

    def test_minimum_r_squared_search_runs(self, lcres):
        out = split_oc_ec(lcres, hr_lim=10)
        assert {'basic', 'ratio'} <= set(out)
        assert len(out['basic']) == N
