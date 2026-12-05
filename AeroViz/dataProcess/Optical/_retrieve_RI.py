"""
Refractive index retrieval from optical measurements.

This module provides functions for retrieving the complex refractive
index of aerosol particles using a grid search minimization approach
based on Mie theory calculations.

Required Columns
----------------
For retrieve_RI:
    - Extinction : Extinction coefficient (Mm-1)
    - Scattering : Scattering coefficient (Mm-1)
    - Absorption : Absorption coefficient (Mm-1)
    - PNSD columns : Particle number size distribution (dN/dlogDp)
"""

import numpy as np
from pandas import DataFrame

from AeroViz.dataProcess.core import validate_inputs

__all__ = ['retrieve_RI', 'grid_search_RI', 'get_required_columns']

# Required columns for optical data
REQUIRED_OPTICAL_COLUMNS = ['Extinction', 'Scattering', 'Absorption']

COLUMN_DESCRIPTIONS = {
    'Extinction': 'Extinction coefficient 消光係數 (Mm-1)',
    'Scattering': 'Scattering coefficient 散射係數 (Mm-1)',
    'Absorption': 'Absorption coefficient 吸收係數 (Mm-1)',
}


def _cross_section_table(n_array, k_array, wavelength, dp) -> tuple:
    """Extinction and scattering cross sections for every (n, k) on a grid.

    Returns two arrays of shape ``(len(n_array) * len(k_array), len(dp))``, in
    ``n``-major order, already multiplied by the geometric cross section, so a
    size distribution turns into coefficients with one matrix product. The Mie
    series depends on the refractive index and the diameters only, never on the
    measurement, which is why one table serves every row of a time series.
    """
    from .mie import calculate_mie_efficiencies

    m = (np.asarray(n_array)[:, None] + 1j * np.asarray(k_array)[None, :]).ravel()
    eff = calculate_mie_efficiencies(m, wavelength, np.asarray(dp, dtype=float))
    cross_section = np.pi / 4 * np.asarray(dp, dtype=float) ** 2 * 1e-6
    return np.asarray(eff['Q_ext']) * cross_section, np.asarray(eff['Q_sca']) * cross_section


# A coefficient this small next to the largest one is not a measurement.
_SCALE_FLOOR = 1e-9


def _resolve_scales(scales, fallback) -> dict:
    """Residual scales for ``ext`` / ``sca`` / ``abs``, each finite and positive.

    ``scales`` may use the short keys or the column names (``Extinction`` ...).
    A missing, zero or non-finite entry falls back to ``fallback[key]``, and to
    1 Mm-1 if that is unusable too (a measured coefficient of exactly zero).

    No scale is allowed below `_SCALE_FLOOR` of the largest one. Absorption is
    extinction minus scattering, so for a particle that does not absorb the
    "measured" absorption is the rounding error of that subtraction, around
    1e-15 Mm-1. Taken as a scale it makes the absorption residual the whole
    objective, and the search then follows rounding noise, which differs from
    one platform to the next.
    """
    names = {'ext': 'Extinction', 'sca': 'Scattering', 'abs': 'Absorption'}
    scales = scales or {}
    unknown = set(scales) - set(names) - set(names.values())
    if unknown:
        raise ValueError(f"scales: unknown key(s) {sorted(unknown)}; use {list(names)} or {list(names.values())}")

    out = {}
    for key, column in names.items():
        for candidate in (scales.get(key, scales.get(column)), fallback.get(key), 1.0):
            if candidate is not None and np.isfinite(candidate) and abs(candidate) > 0:
                out[key] = float(abs(candidate))
                break
    floor = _SCALE_FLOOR * max(out.values())
    return {key: max(value, floor) for key, value in out.items()}


def grid_search_RI(bext_mea: float,
                   bsca_mea: float,
                   babs_mea: float,
                   dp: np.ndarray,
                   ndp: np.ndarray,
                   dlogdp: float = 0.014,
                   wavelength: float = 550,
                   n_range: tuple = (1.33, 1.60),
                   k_range: tuple = (0.00, 0.60),
                   space_size: int = 31,
                   scales: dict | None = None,
                   _tables: dict | None = None
                   ) -> tuple:
    """
    Retrieve the complex refractive index using grid search minimization.

    This function performs a two-stage grid search to find the refractive
    index that best matches the measured optical properties.

    Parameters
    ----------
    bext_mea : float
        Measured extinction coefficient (Mm-1).
    bsca_mea : float
        Measured scattering coefficient (Mm-1).
    babs_mea : float
        Measured absorption coefficient (Mm-1).
    dp : np.ndarray
        Particle diameter array (nm).
    ndp : np.ndarray
        Number concentration for each diameter (dN/dlogDp).
    dlogdp : float, default=0.014
        Logarithmic bin width.
    wavelength : float, default=550
        Wavelength for Mie calculation (nm).
    n_range : tuple, default=(1.33, 1.60)
        Range of real refractive index (n) to search.
    k_range : tuple, default=(0.00, 0.60)
        Range of imaginary refractive index (k) to search.
    space_size : int, default=31
        Number of grid points in each dimension.
    scales : dict, optional
        What one unit of misfit is for each coefficient, in Mm-1: keys
        ``'ext'``, ``'sca'``, ``'abs'``. Each residual is divided by its scale
        before squaring, so the scales decide how the two terms of the
        objective trade off. Default: the measured value itself (a relative
        residual), the only scale a single measurement provides.
        :func:`retrieve_RI` passes the spread of the whole record instead.

    Returns
    -------
    tuple
        (n_retrieved, k_retrieved) - The retrieved refractive index components.
    """
    mea = {'ext': bext_mea, 'sca': bsca_mea, 'abs': babs_mea}
    scale = _resolve_scales(scales, fallback=mea)
    cache = {} if _tables is None else _tables
    ndp = np.asarray(ndp, dtype=float)

    def residuals(n_array, k_array, first, second):
        """Residual on the (n, k) grid, shape (len(n_array), len(k_array))."""
        key = (n_array[0], n_array[-1], len(n_array), k_array[0], k_array[-1], len(k_array))
        if key not in cache:
            cache[key] = _cross_section_table(n_array, k_array, wavelength, dp)
        ext_table, sca_table = cache[key]
        bext_cal = ext_table @ ndp * dlogdp
        bsca_cal = sca_table @ ndp * dlogdp
        cal = {'ext': bext_cal, 'sca': bsca_cal, 'abs': bext_cal - bsca_cal}
        # Chi-squared with each residual in units of its own scale, so neither
        # term dominates merely because scattering is the larger number.
        delta = (((mea[first] - cal[first]) / scale[first]) ** 2
                 + ((mea[second] - cal[second]) / scale[second]) ** 2)
        return delta.reshape(len(n_array), len(k_array))

    # First pass: coarse grid on the (absorption, scattering) residual.
    n_array = np.linspace(n_range[0], n_range[1], num=space_size)
    k_array = np.linspace(k_range[0], k_range[1], space_size)
    ni, ki = np.unravel_index(residuals(n_array, k_array, 'abs', 'sca').argmin(), (space_size, space_size))
    next_n, next_k = n_array[ni], k_array[ki]

    # Second pass: fine grid around that minimum. It minimises the
    # (extinction, scattering) residual on purpose: once the joint absorption +
    # scattering minimum is bracketed, extinction refines it.
    fine_size = 41
    n_fine = np.linspace(max(float(next_n) - 0.02, 1.33), float(next_n) + 0.02, fine_size)
    k_fine = np.linspace(max(float(next_k) - 0.04, 0.0), float(next_k) + 0.04, fine_size)
    ni, ki = np.unravel_index(residuals(n_fine, k_fine, 'ext', 'sca').argmin(), (fine_size, fine_size))

    return n_fine[ni], k_fine[ki]


def retrieve_RI(df_optical: DataFrame,
                df_pnsd: DataFrame,
                dlogdp: float = 0.014,
                wavelength: float = 550,
                n_range: tuple = (1.33, 1.60),
                k_range: tuple = (0.00, 0.60),
                space_size: int = 31,
                scales: dict | None = None
                ) -> DataFrame:
    """
    Retrieve refractive index for a time series of measurements.

    Parameters
    ----------
    df_optical : DataFrame
        Optical measurements with required columns:
        - Extinction : Extinction coefficient (Mm-1)
        - Scattering : Scattering coefficient (Mm-1)
        - Absorption : Absorption coefficient (Mm-1)
    df_pnsd : DataFrame
        Particle number size distribution with diameter columns (nm).
        Column names should be diameter values (e.g., 10.0, 20.0, ...).
    dlogdp : float, default=0.014
        Logarithmic bin width.
    wavelength : float, default=550
        Wavelength for Mie calculation (nm).
    n_range : tuple, default=(1.33, 1.60)
        Range of real refractive index to search.
    k_range : tuple, default=(0.00, 0.60)
        Range of imaginary refractive index to search.
    space_size : int, default=31
        Number of grid points for initial search.
    scales : dict, optional
        What one unit of misfit is for each coefficient (Mm-1), keyed by
        ``'ext'`` / ``'sca'`` / ``'abs'`` or by the column names. The search
        minimises ``((abs_mea - abs_cal) / scale_abs)**2 + ((sca_mea - sca_cal)
        / scale_sca)**2`` on the coarse grid, then the same with extinction in
        place of absorption on the fine grid, so the scales play the part of a
        delta-x: they set how much a miss in one coefficient costs against a
        miss in the other.

        Default: the standard deviation of each coefficient over the rows
        being retrieved, i.e. the statistics of your own record. Pass
        measurement uncertainties instead if you have them. (These used to be
        two constants, 18.23 and 83.67 Mm-1, the spread of the dataset the
        method was first written for; they were applied to every dataset.)

    Returns
    -------
    DataFrame
        Retrieved refractive index with columns: re_real, re_imaginary. The
        scales actually used are in ``attrs['residual_scales']``.

    Raises
    ------
    ValueError
        If required columns are missing from df_optical or df_pnsd is empty.

    Examples
    --------
    >>> cols = get_required_columns()
    >>> print(cols['retrieve_RI'])
    """
    from pandas import concat

    # Validate optical data
    validate_inputs(df_optical, REQUIRED_OPTICAL_COLUMNS, 'retrieve_RI', COLUMN_DESCRIPTIONS)

    # Validate PNSD data
    if df_pnsd is None or df_pnsd.empty:
        raise ValueError(
            "\nretrieve_RI() 需要粒徑分布資料！\n"
            "  必要輸入: df_pnsd (Particle Number Size Distribution)\n"
            "  欄位格式: 粒徑值作為欄位名稱 (nm)"
        )

    combined = concat([df_optical, df_pnsd], axis=1).dropna()
    dp = np.array(df_pnsd.columns, dtype=float)

    results = []
    # Mie tables shared by every row: the coarse grid is identical for all of
    # them, and rows landing on the same coarse minimum share a fine grid.
    tables: dict = {}

    spread = combined[REQUIRED_OPTICAL_COLUMNS].std()
    used = _resolve_scales(scales, fallback={'ext': spread['Extinction'], 'sca': spread['Scattering'],
                                             'abs': spread['Absorption']})

    for idx, row in combined.iterrows():
        bext_mea = row['Extinction']
        bsca_mea = row['Scattering']
        babs_mea = row['Absorption']
        ndp = np.array(row[df_pnsd.columns])

        n_ret, k_ret = grid_search_RI(
            bext_mea, bsca_mea, babs_mea,
            dp, ndp, dlogdp, wavelength,
            n_range, k_range, space_size, scales=used, _tables=tables
        )

        results.append({'re_real': n_ret, 're_imaginary': k_ret})

    result_df = DataFrame(results, index=combined.index)

    # A retrieval sitting on the lower bound means the size distribution
    # scatters more than was measured even as water: the search is not telling
    # you the index, it is telling you the two inputs disagree.
    at_bound = float((result_df['re_real'] <= n_range[0] + 1e-9).mean()) if len(result_df) else 0.0
    if at_bound > 0.5:
        import warnings
        warnings.warn(
            f"retrieve_ri: {at_bound:.0%} of the rows came back at the lower bound of the search "
            f"(n = {n_range[0]}). The size distribution then predicts more scattering than was measured "
            f"at any allowed index, so the result is not a retrieval. Check that both inputs describe the "
            f"same aerosol: the same humidity state (an ambient PSD with dried-nephelometer scattering "
            f"does this; dry it first with SizeDist.to_dry), the same size cut, dN/dlogDp in #/cm3 with "
            f"diameters in nm, and the right dlogdp.",
            stacklevel=3)

    result_df = result_df.reindex(df_optical.index)
    result_df.attrs['residual_scales'] = used
    return result_df


def get_required_columns() -> dict:
    """
    Get required column names for refractive index retrieval.

    Returns
    -------
    dict
        Dictionary with function names as keys and required columns as values.

    Examples
    --------
    >>> cols = get_required_columns()
    >>> print(cols['retrieve_RI'])
    """
    return {
        'retrieve_RI': {
            'df_optical': REQUIRED_OPTICAL_COLUMNS.copy(),
            'df_pnsd': 'Diameter values as column names (nm)'
        },
        'grid_search_RI': {
            'description': '單點反演，需提供標量值',
            'inputs': ['bext_mea', 'bsca_mea', 'babs_mea', 'dp (array)', 'ndp (array)']
        }
    }
