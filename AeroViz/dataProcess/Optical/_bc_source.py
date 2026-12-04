"""
Black-carbon source apportionment with the Aethalometer model.

Splits the absorption measured at two wavelengths into a fossil-fuel and a
wood-burning part, each assumed to follow its own power law in wavelength
(Sandradewi et al., 2008).
"""

import numpy as np
from pandas import DataFrame

__all__ = ['calculate_bc_source_apportionment']


def calculate_bc_source_apportionment(df_abs: DataFrame,
                                      wavelengths: tuple[int, int] = (470, 950),
                                      aae_ff: float = 1.0,
                                      aae_wb: float = 2.0,
                                      ebc: str | None = 'eBC',
                                      clip: bool = False) -> DataFrame:
    """
    Apportion absorption (and eBC) to fossil fuel and wood burning.

    Two sources are assumed, each with a fixed absorption Ångström exponent:

        abs(λ) = abs_ff(λ) + abs_wb(λ)
        abs_ff(λ1) / abs_ff(λ2) = (λ1 / λ2)^(-aae_ff)
        abs_wb(λ1) / abs_wb(λ2) = (λ1 / λ2)^(-aae_wb)

    Solving the pair at the short (λ1) and long (λ2) wavelength gives

        abs_wb(λ2) = [abs(λ1) - abs(λ2) (λ1/λ2)^(-aae_ff)]
                     / [(λ1/λ2)^(-aae_wb) - (λ1/λ2)^(-aae_ff)]
        abs_ff(λ2) = abs(λ2) - abs_wb(λ2)
        BB         = 100 * abs_wb(λ2) / abs(λ2)

    Parameters
    ----------
    df_abs : DataFrame
        Absorption coefficients (Mm-1) in columns named ``abs_<wavelength>``.
        May also carry an equivalent-black-carbon column (see `ebc`).
    wavelengths : (int, int), default (470, 950)
        Short and long wavelength (nm) used for the split.
    aae_ff : float, default 1.0
        Absorption Ångström exponent of fossil-fuel (traffic) BC.
    aae_wb : float, default 2.0
        Absorption Ångström exponent of wood-burning aerosol. Must exceed
        `aae_ff`.
    ebc : str or None, default 'eBC'
        Name of the eBC column to split by the same fraction. Skipped when
        the column is absent or `ebc` is None.
    clip : bool, default False
        Limit BB to 0-100 % (and the absorption split accordingly), as the
        AE33 does for the value it reports. By default out-of-range values
        are kept, because they show where the two-source assumption fails.

    Returns
    -------
    DataFrame
        - ``abs_ff``, ``abs_wb``: absorption of each source at the long
          wavelength (Mm-1)
        - ``BB``: wood-burning share of that absorption (%)
        - ``eBC_ff``, ``eBC_wb``: eBC of each source, when an eBC column is given

        ``attrs['bc_source_apportionment']`` records the wavelengths, the two
        exponents, and how many rows fell below 0 % or above 100 % before any
        clipping.

    Notes
    -----
    The result depends strongly on the two exponents, which are site and
    fuel specific. The defaults (1.0 and 2.0) are those of Sandradewi et al.
    (2008) and of the AE33 firmware; Zotter et al. (2017) recommend 0.90 and
    1.68 from radiocarbon measurements. Anything else that absorbs more at
    short wavelengths, such as coal smoke or secondary brown carbon, is
    counted as wood burning.

    References
    ----------
    - Sandradewi, J. et al. (2008). Environ. Sci. Technol., 42, 3316-3323.
    - Zotter, P. et al. (2017). Atmos. Chem. Phys., 17, 4229-4249.
    - Drinovec, L. et al. (2015). Atmos. Meas. Tech., 8, 1965-1979.
    """
    if df_abs is None or len(df_abs) == 0:
        raise ValueError('bc_source_apportionment needs multi-wavelength absorption data.')

    try:
        wl_short, wl_long = (int(w) for w in wavelengths)
    except (TypeError, ValueError):
        raise ValueError(f'wavelengths must be two numbers (short, long), got {wavelengths!r}.') from None
    if wl_short >= wl_long:
        raise ValueError(f'The first wavelength must be shorter than the second, got {wavelengths!r}.')
    if not aae_wb > aae_ff:
        raise ValueError(f'aae_wb ({aae_wb}) must be larger than aae_ff ({aae_ff}).')

    missing = [c for c in (f'abs_{wl_short}', f'abs_{wl_long}') if c not in df_abs.columns]
    if missing:
        available = sorted(c for c in df_abs.columns if str(c).startswith('abs_'))
        raise ValueError(f'Missing column(s) {missing}; available absorption columns: {available}.')

    abs_short = df_abs[f'abs_{wl_short}'].astype(float)
    abs_long = df_abs[f'abs_{wl_long}'].astype(float).where(lambda s: s > 0)

    ratio = wl_short / wl_long
    k_ff, k_wb = ratio ** -aae_ff, ratio ** -aae_wb

    fraction = (abs_short / abs_long - k_ff) / (k_wb - k_ff)

    info = {
        'wavelengths': (wl_short, wl_long),
        'aae_ff': float(aae_ff),
        'aae_wb': float(aae_wb),
        'clipped': bool(clip),
        'n_valid': int(fraction.notna().sum()),
        'n_below_0': int((fraction < 0).sum()),
        'n_above_100': int((fraction > 1).sum()),
    }

    if clip:
        fraction = fraction.clip(lower=0, upper=1)

    result = DataFrame(index=df_abs.index)
    result['abs_wb'] = fraction * abs_long
    result['abs_ff'] = abs_long - result['abs_wb']
    result['BB'] = fraction * 100
    result = result[['abs_ff', 'abs_wb', 'BB']]

    if ebc is not None and ebc in df_abs.columns:
        ebc_total = df_abs[ebc].astype(float)
        result['eBC_ff'] = ebc_total * (1 - fraction)
        result['eBC_wb'] = ebc_total * fraction

    result = result.replace([np.inf, -np.inf], np.nan)
    result.attrs['bc_source_apportionment'] = info
    return result
