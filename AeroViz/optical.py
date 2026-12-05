"""Top-level optical-processing functions; convenience wrappers — see
`AeroViz.dataProcess.Optical.*` for full algorithm details."""

from __future__ import annotations

import numpy as np
import pandas as pd

__all__ = [
    # Bulk extinction / Mie
    'optical_basic',
    'improve',
    'gas_extinction',
    'retrieve_ri',
    'brown_carbon',
    'bc_source_apportionment',
    'mie',
    # One-shot lognormal entries
    'mie_lognormal',
    'mie_multimodal',
    # Angular scattering
    'scattering_function',
    'scattering_function_sd',
    'phase_matrix',
    'nephelometer_truncation_correction',
    # Core-shell Mie (Aden-Kerker)
    'mie_core_shell',
    'mie_core_shell_sd',
    # Inverse problems (RI retrieval)
    'iterative_inversion',
    'iterative_inversion_sd',
    'contour_intersection',
]


def optical_basic(df_sca, df_abs, df_mass=None, df_no2=None, df_temp=None) -> pd.DataFrame:
    """Compute basic optical properties (extinction, SSA, MEE/MSE/MAE, Ångström
    exponents) from measured scattering and absorption.

    Parameters
    ----------
    df_sca : DataFrame
        Scattering, with columns ``sca_550`` (Mm⁻¹) and ``SAE``.
    df_abs : DataFrame
        Absorption, with columns ``abs_550`` (Mm⁻¹), ``AAE`` and ``eBC`` (ng/m³).
    df_mass : Series or one-column DataFrame, optional
        PM mass concentration (μg/m³), used for mass efficiencies.
    df_no2 : Series or one-column DataFrame, optional
        NO2 concentration (ppb), used to subtract gas absorption.
    df_temp : Series or one-column DataFrame, optional
        Ambient temperature (°C), used in gas-extinction correction.

    Returns
    -------
    DataFrame
        Derived optical properties.
    """
    from AeroViz.dataProcess.Optical._extinction import _basic
    return _basic(df_sca, df_abs, df_mass, df_no2, df_temp)


def improve(df_mass, df_RH=None, method='revised', df_nh4_status=None,
            df_ext=None, oa_oc_ratio=1.8, upper_bounds=None) -> dict:
    """Calculate extinction using the IMPROVE equation.

    Parameters
    ----------
    df_mass : DataFrame
        Reconstructed mass concentrations. Required columns depend on `method`:
        - 'revised' / 'modified': AS, AN, OM, Soil, SS, EC
        - 'localized':            AS, AN, POC, SOC, Soil, SS, EC
    df_RH : DataFrame, optional
        Relative humidity (%).
    method : {'revised', 'modified', 'localized'}, default 'revised'
        IMPROVE variant.
    df_nh4_status : DataFrame, optional
        NH4 status from chemistry reconstruction; rows flagged
        'Deficiency' are excluded.
    df_ext : DataFrame, optional
        Measured extinction with 'Scattering' and 'Absorption' columns
        (Mm⁻¹). Required for method='localized'.
    oa_oc_ratio : float, default 1.8
        OA/OC conversion ratio (method='localized' only).
    upper_bounds : dict, optional
        Upper bounds for MLR coefficients (method='localized' only).

    Returns
    -------
    dict
        Keys include 'dry', 'wet', 'ALWC', 'fRH'; method='localized'
        adds 'coefficients' and 'regression'.
    """
    from AeroViz.dataProcess.Optical._IMPROVE import revised, modified, localized

    if method == 'revised':
        return revised(df_mass, df_RH, df_nh4_status)
    if method == 'modified':
        return modified(df_mass, df_RH, df_nh4_status)
    if method == 'localized':
        if df_ext is None:
            raise ValueError(
                "method='localized' requires df_ext with 'Scattering' and "
                "'Absorption' columns to fit POA/SOA mass scattering "
                "efficiencies via MLR."
            )
        return localized(df_mass, df_ext, df_RH, df_nh4_status,
                         oa_oc_ratio=oa_oc_ratio, upper_bounds=upper_bounds)
    raise ValueError(
        f"method must be 'revised', 'modified', or 'localized', got '{method}'"
    )


def gas_extinction(df_no2, df_temp) -> pd.DataFrame:
    """Calculate gas contribution to extinction (Rayleigh + NO2 absorption).

    Parameters
    ----------
    df_no2 : DataFrame
        NO2 concentration (ppb).
    df_temp : DataFrame
        Ambient temperature (°C).

    Returns
    -------
    DataFrame
        Columns: ScatteringByGas, AbsorptionByGas, ExtinctionByGas (Mm⁻¹).
    """
    from AeroViz.dataProcess.Optical._IMPROVE import gas_extinction as _gas_ext
    return _gas_ext(df_no2, df_temp)


def retrieve_ri(df_optical, df_pnsd, dlogdp=0.014, wavelength=550, scales=None) -> pd.DataFrame:
    """Retrieve complex refractive index from co-located optical and PSD data.

    Parameters
    ----------
    df_optical : DataFrame
        Optical data with Extinction, Scattering, and Absorption columns.
    df_pnsd : DataFrame
        Particle number size distribution.
    dlogdp : float, default 0.014
        Logarithmic bin width.
    wavelength : float, default 550
        Wavelength in nm.
    scales : dict, optional
        What one unit of misfit is for each coefficient (Mm⁻¹), keys ``'ext'``,
        ``'sca'``, ``'abs'``: each residual is divided by its scale, so they
        set how a miss in absorption trades against a miss in scattering.
        Default: the standard deviation of each coefficient in ``df_optical``
        (over the rows that have a size distribution). Pass measurement
        uncertainties if you have them.

    Returns
    -------
    DataFrame
        Retrieved RI with `re_real` and `re_imaginary` columns; the scales
        used are in ``attrs['residual_scales']``.
    """
    from AeroViz.dataProcess.Optical._retrieve_RI import retrieve_RI
    return retrieve_RI(df_optical, df_pnsd, dlogdp, wavelength, scales=scales)


def brown_carbon(df_abs, wavelengths=None, ref_wavelength=880, aae_bc=1.0) -> pd.DataFrame:
    """Separate BC and BrC absorption using the AAE approach.

    Parameters
    ----------
    df_abs : DataFrame
        Absorption coefficients at multiple wavelengths (Mm⁻¹), with
        columns named like 'abs_370', 'abs_470', ..., 'abs_880'.
    wavelengths : list[int], optional
        Wavelengths to compute BrC for. Default: [370, 470, 520, 590, 660].
    ref_wavelength : int, default 880
        Reference wavelength assumed to be pure-BC absorption.
    aae_bc : float, default 1.0
        AAE assumed for Black Carbon.

    Returns
    -------
    DataFrame
        BC/BrC absorption, BrC fraction at each wavelength, and AAE_BrC.
    """
    from AeroViz.dataProcess.Optical._derived import calculate_BrC_absorption
    return calculate_BrC_absorption(
        df_abs=df_abs,
        wavelengths=wavelengths,
        ref_wavelength=ref_wavelength,
        aae_bc=aae_bc,
    )


def bc_source_apportionment(df_abs, wavelengths=(470, 950), aae_ff=1.0, aae_wb=2.0,
                            ebc='eBC', clip=False) -> pd.DataFrame:
    """Split absorption and eBC into fossil fuel and wood burning (Aethalometer model).

    Assumes two sources with fixed absorption Ångström exponents and solves
    for their shares from the absorption at two wavelengths
    (Sandradewi et al., 2008). This is a different question from
    `brown_carbon`, which separates BC from BrC absorption.

    Parameters
    ----------
    df_abs : DataFrame
        Absorption coefficients (Mm⁻¹) in columns named like 'abs_470' and
        'abs_950'; an 'eBC' column is split too when present. The output of
        `RawDataReader('AE33', ...)` can be passed directly.
    wavelengths : (int, int), default (470, 950)
        Short and long wavelength (nm) used for the split.
    aae_ff : float, default 1.0
        Absorption Ångström exponent of fossil-fuel BC.
    aae_wb : float, default 2.0
        Absorption Ångström exponent of wood-burning aerosol.
    ebc : str or None, default 'eBC'
        eBC column to split by the same fraction; skipped when absent.
    clip : bool, default False
        Limit BB to 0–100 %, as the AE33 does. Left off by default so that
        out-of-range values, which mark where the two-source assumption
        fails, stay visible.

    Returns
    -------
    DataFrame
        'abs_ff', 'abs_wb' (Mm⁻¹ at the long wavelength), 'BB' (wood-burning
        share, %), and 'eBC_ff', 'eBC_wb' when eBC is given.
        `attrs['bc_source_apportionment']` records the settings and the
        number of rows outside 0–100 %.

    Notes
    -----
    The defaults (1.0, 2.0 at 470/950 nm) are the AE33 firmware's, so
    `clip=True` reproduces the instrument's own BB (%). The exponents are
    site specific; Zotter et al. (2017) recommend 0.90 and 1.68.
    """
    from AeroViz.dataProcess.Optical._bc_source import calculate_bc_source_apportionment
    return calculate_bc_source_apportionment(
        df_abs=df_abs,
        wavelengths=wavelengths,
        aae_ff=aae_ff,
        aae_wb=aae_wb,
        ebc=ebc,
        clip=clip,
    )


# =============================================================================
# Mie consolidation
# =============================================================================

def _is_mixing_table(ri: pd.DataFrame) -> bool:
    """Return True iff `ri` is a DataFrame with at least one
    `*_volume_ratio` column."""
    return isinstance(ri, pd.DataFrame) and any(
        str(c).endswith('_volume_ratio') for c in ri.columns
    )


def _mixing_table_to_complex_ri(ri_table: pd.DataFrame,
                                wavelength: float) -> np.ndarray:
    """Compute an effective complex RI per row by volume-weighted average
    of the species refractive indices for the given mixing table."""
    from AeroViz.dataProcess.core import REFRACTIVE_INDEX

    # Pick the wavelength key whose value is numerically closest to the
    # requested wavelength so that 450/550 nm constants are reused naturally.
    available = {int(k): k for k in REFRACTIVE_INDEX}
    key = available[min(available, key=lambda w: abs(w - wavelength))]
    species_ri = REFRACTIVE_INDEX[key]

    eff = np.zeros(len(ri_table), dtype=complex)
    for col in ri_table.columns:
        col = str(col)
        if not col.endswith('_volume_ratio'):
            continue
        species = col[: -len('_volume_ratio')]
        if species not in species_ri:
            continue
        eff = eff + species_ri[species] * ri_table[col].values
    return eff


def mie(df_psd, ri, wavelength=550, mixing=None, distribution=False) -> pd.DataFrame | dict:
    """Compute Mie optical properties from a particle size distribution.

    Parameters
    ----------
    df_psd : DataFrame
        PSD with rows = time, columns = diameters (nm).
    ri : Series of complex | DataFrame
        Refractive index. EITHER:
          - Series of complex numbers, one per row → single-material Mie
          - DataFrame with columns ending in '_volume_ratio' → species mixing
            table (one column per species, values in [0, 1])
    wavelength : float, default 550
        Wavelength in nm.
    mixing : {'internal', 'external', 'both'}, optional
        Only used when ri is a mixing table.
        - 'internal' (default if not given): all species mixed within
          each particle
        - 'external': each species contributes independently
        - 'both': compute and return both
    distribution : bool, default False
        False → return total ext/sca/abs (Mm⁻¹) per row.
        True  → return per-bin dExt/dSca/dAbs (Mm⁻¹) distributions.

    Returns
    -------
    DataFrame | dict
        - mixing in (None/'internal'/'external'): DataFrame
        - mixing == 'both': dict {'internal': DataFrame, 'external': DataFrame}
    """
    from AeroViz.dataProcess.Optical.mie import (
        Mie_SD,
        internal_mixing,
        external_mixing,
        calculate_extinction_distribution,
    )

    from AeroViz.dataProcess.SizeDistr.units import without_qc_flag
    df_psd = without_qc_flag(df_psd)

    if mixing is not None and mixing not in ('internal', 'external', 'both'):
        raise ValueError(
            f"mixing must be one of None, 'internal', 'external', 'both'; "
            f"got '{mixing}'"
        )

    # --- Detect single-material vs mixing-table ---
    if _is_mixing_table(ri):
        # Mixing-table dispatch
        if distribution:
            raise NotImplementedError(
                "distribution=True with a mixing-table RI is not yet "
                "supported. Reduce the table to a single complex RI per "
                "row (e.g. volume-weighted) and pass it as a Series."
            )

        chosen = mixing or 'internal'

        if chosen == 'internal':
            eff_ri = _mixing_table_to_complex_ri(ri, wavelength)
            return internal_mixing(
                df_psd,
                pd.Series(eff_ri, index=ri.index),
                wavelength=wavelength,
            )

        # external_mixing expects volume-fraction columns WITHOUT the
        # '_volume_ratio' suffix — strip it for the call.
        stripped = ri.rename(
            columns={
                c: str(c)[: -len('_volume_ratio')]
                for c in ri.columns
                if str(c).endswith('_volume_ratio')
            }
        )

        if chosen == 'external':
            return external_mixing(df_psd, stripped, wavelength=wavelength)

        # chosen == 'both'
        eff_ri = _mixing_table_to_complex_ri(ri, wavelength)
        internal_df = internal_mixing(
            df_psd, pd.Series(eff_ri, index=ri.index), wavelength=wavelength,
        )
        external_df = external_mixing(df_psd, stripped, wavelength=wavelength)
        return {'internal': internal_df, 'external': external_df}

    # --- Single-material path ---
    if mixing is not None:
        raise ValueError(
            "mixing= is only valid when ri is a mixing table (DataFrame "
            "with '*_volume_ratio' columns)."
        )

    # Accept Series-of-complex, or 1-column complex DataFrame, or numpy array
    if isinstance(ri, pd.DataFrame):
        if ri.shape[1] != 1 or not np.issubdtype(
            ri.iloc[:, 0].dtype, np.complexfloating
        ):
            raise ValueError(
                "Single-material RI must be a Series of complex numbers "
                "(or a single-column DataFrame of complex dtype). For a "
                "species mixing table, use columns ending in "
                "'_volume_ratio'."
            )
        ri_array = ri.iloc[:, 0].values
    elif isinstance(ri, pd.Series):
        ri_array = ri.values
    else:
        ri_array = np.asarray(ri)

    if distribution:
        # calculate_extinction_distribution returns dict with 'ext','sca',
        # 'abs','diameter' as numpy arrays. Wrap into a tidy DataFrame
        # keyed by diameter and named by quantity, matching the
        # "per-bin dExt/dSca/dAbs distributions" contract.
        diameter = df_psd.columns.values.astype(float)
        result = calculate_extinction_distribution(
            refractive_index=ri_array,
            wavelength=wavelength,
            diameter=diameter,
            number_conc=df_psd.values,
        )

        # 1D PSD (single row) → squeeze yields (n_bins,)
        # 2D PSD → (n_times, n_bins). For consistency, always return a
        # dict of DataFrames keyed by quantity with rows=time, cols=Dp.
        ext_arr = np.atleast_2d(result['ext'])
        sca_arr = np.atleast_2d(result['sca'])
        abs_arr = np.atleast_2d(result['abs'])

        index = df_psd.index
        cols = diameter

        return {
            'ext': pd.DataFrame(ext_arr, index=index, columns=cols),
            'sca': pd.DataFrame(sca_arr, index=index, columns=cols),
            'abs': pd.DataFrame(abs_arr, index=index, columns=cols),
        }

    # Scalar ext/sca/abs per row via Mie_SD
    return Mie_SD(ri_array, wavelength, df_psd)


# =============================================================================
# Lognormal PSD shortcuts (Phase 2)
# =============================================================================

def mie_lognormal(refractive_index, wavelength=550, *, geo_mean=200,
                  geo_std=2.0, total_number=None, n_bins=167,
                  dp_range=(1, 2500), total_volume=None, total_mass=None,
                  density=None, mode='number') -> dict:
    """One-shot Mie optics from a single lognormal PSD.

    The mode's amount is one of ``total_number`` (#/cm³, default 1e6),
    ``total_volume`` (µm³/cm³) or ``total_mass`` (µg/m³, with ``density``
    in g/cm³); ``mode='volume'`` reads ``geo_mean`` as the volume-mode
    median. Convenience wrapper that builds the PSD internally then calls
    :func:`Mie_SD`. See :mod:`AeroViz.dataProcess.Optical.mie` for
    parameter details.

    Returns
    -------
    dict
        Keys ``ext``, ``sca``, ``abs`` (Mm⁻¹).
    """
    from AeroViz.dataProcess.Optical.mie import mie_lognormal as _impl
    return _impl(
        refractive_index, wavelength,
        geo_mean=geo_mean, geo_std=geo_std,
        total_number=total_number, n_bins=n_bins, dp_range=dp_range,
        total_volume=total_volume, total_mass=total_mass, density=density,
        mode=mode,
    )


def mie_multimodal(refractive_index, wavelength=550, *, modes,
                   n_bins=167, dp_range=(1, 2500), amount='number',
                   density=None, mode='number') -> dict:
    """Mie optics for a multi-modal lognormal PSD.

    ``modes`` is a sequence of ``(geo_mean, geo_std, amount)`` tuples, the
    amount in #/cm³, µm³/cm³ or µg/m³ according to ``amount=`` (mass needs
    ``density``); their lognormal distributions are summed onto a shared
    diameter grid before the Mie integration.

    Returns
    -------
    dict
        Keys ``ext``, ``sca``, ``abs`` (Mm⁻¹).
    """
    from AeroViz.dataProcess.Optical.mie import mie_multimodal as _impl
    return _impl(
        refractive_index, wavelength,
        modes=modes, n_bins=n_bins, dp_range=dp_range,
        amount=amount, density=density, mode=mode,
    )


# =============================================================================
# Angular scattering (Phase 3)
# =============================================================================

def scattering_function(m, wavelength, diameter, angles=None, space='theta') -> dict:
    """Single-particle angular scattering pattern (Mie phase function).

    Returns dict with ``angles``, ``SL`` (parallel-polarised),
    ``SR`` (perpendicular), ``SU`` (unpolarised average).
    """
    from AeroViz.dataProcess.Optical.mie_angular import scattering_function as _impl
    return _impl(m, wavelength, diameter, angles=angles, space=space)


def scattering_function_sd(m, wavelength, dp, ndp, angles=None,
                           space='theta', psd_type='auto') -> dict:
    """PSD-integrated angular scattering pattern.

    Returns dict with the same keys as :func:`scattering_function`
    but PSD-integrated.
    """
    from AeroViz.dataProcess.Optical.mie_angular import scattering_function_sd as _impl
    return _impl(m, wavelength, dp, ndp, angles=angles,
                 space=space, psd_type=psd_type)


def phase_matrix(m, wavelength, diameter, mu=None) -> dict:
    """Single-particle Mueller phase matrix (S₁₁, S₁₂, S₃₃, S₃₄).

    Returns dict with keys ``mu``, ``S11``, ``S12``, ``S33``, ``S34``.
    """
    from AeroViz.dataProcess.Optical.mie_angular import phase_matrix as _impl
    return _impl(m, wavelength, diameter, mu=mu)


def nephelometer_truncation_correction(sae, wavelength=550, instrument='NEPH') -> float | np.ndarray:
    """Anderson & Ogren (1998) truncation correction for nephelometers.

    Multiplicative factor to apply to uncorrected scattering for an
    integrating nephelometer (TSI 3563 default; Aurora 3000 also
    tabulated). ``sae`` is the scattering Ångström exponent.
    """
    from AeroViz.dataProcess.Optical.mie_angular import nephelometer_truncation_correction as _impl
    return _impl(sae, wavelength=wavelength, instrument=instrument)


# =============================================================================
# Core-shell Mie / Aden-Kerker theory (Phase 4)
# =============================================================================

def mie_core_shell(m_core, m_shell, d_core, d_total, wavelength) -> dict:
    """Aden-Kerker coated-sphere Mie efficiencies (single particle).

    Returns dict with the same 7 keys as
    :func:`calculate_mie_efficiencies`: ``Q_ext``, ``Q_sca``, ``Q_abs``,
    ``g``, ``Q_pr``, ``Q_back``, ``Q_ratio``.
    """
    from AeroViz.dataProcess.Optical.mie_core_shell import mie_core_shell as _impl
    return _impl(m_core, m_shell, d_core, d_total, wavelength)


def mie_core_shell_sd(m_core, m_shell, dp_core, dp_total, ndp,
                     wavelength=550, psd_type='dNdlogDp') -> dict:
    """PSD-integrated Aden-Kerker coated-sphere Mie.

    Returns dict ``ext``, ``sca``, ``abs`` (Mm⁻¹) plus ``g_eff``
    (scattering-weighted mean asymmetry parameter).
    """
    from AeroViz.dataProcess.Optical.mie_core_shell import mie_core_shell_sd as _impl
    return _impl(m_core, m_shell, dp_core, dp_total, ndp,
                 wavelength=wavelength, psd_type=psd_type)


# =============================================================================
# Inverse problems / RI retrieval (Phase 5)
# =============================================================================

def iterative_inversion(b_ext, b_sca, b_abs, lognormal_params,
                        wavelength=550, n_initial=1.5, k_initial=0.01) -> dict:
    """Newton-Raphson RI retrieval from measured (Bext, Bsca, Babs).

    PSD is described by ``lognormal_params``, a dict with keys
    ``geo_mean``, ``geo_std``, ``total_number``.

    Returns dict with ``n``, ``k``, ``iterations``, ``converged``,
    ``residuals``.
    """
    from AeroViz.dataProcess.Optical.mie_inverse import iterative_inversion as _impl
    return _impl(b_ext, b_sca, b_abs, lognormal_params,
                 wavelength=wavelength,
                 n_initial=n_initial, k_initial=k_initial)


def iterative_inversion_sd(b_ext, b_sca, b_abs, dp, ndp,
                            wavelength=550, n_initial=1.5, k_initial=0.01) -> dict:
    """Newton-Raphson RI retrieval with explicit PSD (dp, ndp arrays)."""
    from AeroViz.dataProcess.Optical.mie_inverse import iterative_inversion_sd as _impl
    return _impl(b_ext, b_sca, b_abs, dp, ndp,
                 wavelength=wavelength,
                 n_initial=n_initial, k_initial=k_initial)


def contour_intersection(b_ext, b_sca, b_abs, lognormal_params,
                          wavelength=550, n_range=(1.3, 2.0),
                          k_range=(0, 0.5), grid=51) -> dict:
    """Contour-intersection RI retrieval (Sumlin 2018 method)."""
    from AeroViz.dataProcess.Optical.mie_inverse import contour_intersection as _impl
    return _impl(b_ext, b_sca, b_abs, lognormal_params,
                 wavelength=wavelength,
                 n_range=n_range, k_range=k_range, grid=grid)
