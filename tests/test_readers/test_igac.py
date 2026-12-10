"""Tests for IGAC (Ion Chromatograph) reader."""
import pytest
from .base import BaseReaderTest


@pytest.mark.igac
class TestIGACReader(BaseReaderTest):
    INSTRUMENT = 'IGAC'


@pytest.mark.igac
class TestIGACMetaWiring:
    """`IGAC` reads its detection limits and measurement ranges from `meta`.

    No IGAC fixture is available, so `_QC` is exercised directly on a synthetic
    frame. What matters here is that the vendor spec in
    `config/supported_instruments.py` is the single source of truth — there used
    to be a second, disagreeing copy as a class attribute.
    """

    @staticmethod
    def _reader(tmp_path):
        from AeroViz.rawDataReader.script.IGAC import Reader

        return Reader(path=tmp_path, qc=True, log=False)

    def test_mdl_comes_from_config(self, tmp_path):
        from AeroViz.rawDataReader.config.supported_instruments import meta

        reader = self._reader(tmp_path)
        expected = {k: v for k, v in meta['IGAC']['MDL'].items() if v is not None}

        assert reader.MDL == expected
        # Unmeasured species (None in the spec) are dropped, not treated as 0.
        for species in ('HF', 'F-', 'PO43-'):
            assert species not in reader.MDL

    def test_mr_comes_from_config(self, tmp_path):
        from AeroViz.rawDataReader.config.supported_instruments import meta

        reader = self._reader(tmp_path)
        expected = {k: v for k, v in meta['IGAC']['MR'].items() if v is not None}

        assert reader.MR == expected

    @staticmethod
    def _frame():
        import pandas as pd

        idx = pd.date_range('2024-01-01', periods=3, freq='1h')
        # Row 1: ordinary. Row 2: SO42- above its measurement range (300).
        # Row 3: NH4+ below its MDL (0.08) but otherwise fine.
        df = pd.DataFrame(
            {'NH4+': [2.0, 2.1, 0.01],
             'SO42-': [5.0, 999.0, 4.8],
             'NO3-': [3.0, 3.1, 2.9],
             'Na+': [0.5, 0.6, 0.55],
             'Cl-': [0.4, 0.45, 0.42],
             'HNO3': [1.0, 1.1, 1.05],
             'NH3': [2.0, 2.2, 2.1]},
            index=idx,
        )
        df.index.name = 'time'
        return df

    def test_ion_balance_ratio_is_in_equivalents(self):
        import pandas as pd

        from AeroViz.rawDataReader.script.IGAC import Reader

        # 18.04 µg NH4+ = 1 µeq; 96.06 µg SO42- = 2 µeq → 0.5, not the mass ratio 0.19
        df = pd.DataFrame({'NH4+': [18.04], 'SO42-': [96.06]})
        assert Reader.ion_balance_ratio(df).iloc[0] == pytest.approx(0.5)

    def test_ion_balance_flags_a_charge_imbalance_the_mass_ratio_hides(self, tmp_path):
        """Row 10 has the same cation *mass* as the others, but as K+ instead of
        NH4+: about half the charge. The mass ratio cannot see it; equivalents do."""
        import pandas as pd

        idx = pd.date_range('2024-01-01', periods=11, freq='1h')
        nh4 = [1.90, 1.95, 2.00, 2.05, 2.10, 1.92, 1.97, 2.02, 2.07, 2.00, 0.01]
        df = pd.DataFrame({'NH4+': nh4,
                           'K+': [0.0] * 10 + [1.99],
                           'SO42-': [5.0] * 11, 'NO3-': [3.0] * 11},
                          index=idx)
        df.index.name = 'time'
        out = self._reader(tmp_path)._QC(df)

        assert 'Ion Balance' in out['QC_Flag'].iloc[10]
        assert not out['QC_Flag'].iloc[:10].str.contains('Ion Balance').any()

    def test_ion_balance_is_silent_without_anions(self, tmp_path):
        import pandas as pd

        idx = pd.date_range('2024-01-01', periods=3, freq='1h')
        df = pd.DataFrame({'NH4+': [1.0, 2.0, 3.0], 'Na+': [0.1, 0.2, 0.3]}, index=idx)
        df.index.name = 'time'
        out = self._reader(tmp_path)._QC(df)

        assert not out['QC_Flag'].str.contains('Ion Balance').any()

    def test_gases_are_kept(self, tmp_path):
        """Gas species in the spec used to be dropped: IGAC is a gas *and*
        aerosol monitor, and the config lists MDLs for HNO3 / NH3 / HCl / ..."""
        df = self._reader(tmp_path)._QC(self._frame())

        assert 'HNO3' in df.columns
        assert 'NH3' in df.columns

    def test_above_mr_is_flagged(self, tmp_path):
        df = self._reader(tmp_path)._QC(self._frame())

        assert 'Above MR' in df['QC_Flag'].iloc[1]

    def test_below_mdl_is_not_flagged(self, tmp_path):
        """A below-MDL value is a low measurement, not a broken row — flagging it
        would NaN every other species measured in the same hour."""
        df = self._reader(tmp_path)._QC(self._frame())

        assert 'Below MDL' not in df['QC_Flag'].iloc[2]

    def test_below_mdl_is_reported_per_column(self, tmp_path):
        """It is a diagnostic instead: counted per species."""
        reader = self._reader(tmp_path)
        frame = self._frame()
        report = reader.log_below_mdl(frame, reader.MDL)

        nh4 = report.set_index('column').loc['NH4+']
        assert nh4['below'] == 1
        assert nh4['measured'] == 3
