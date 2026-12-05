import json
import math
from pathlib import Path
from typing import Any, Literal

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.figure import FigureBase
from matplotlib.pyplot import Figure, Axes

from AeroViz.dataProcess.Optical.mie_kernels import ScatteringFunction
from AeroViz.dataProcess.Optical.mie import (Mie_Q, Mie_MEE, mie_lognormal, generate_lognormal_psd,
                                             calculate_extinction_distribution, _integrate_psd)
from AeroViz.plot.utils import *

__all__ = ['mie_efficiency',
           'imaginary_index_effect',
           'refractive_index_map',
           'Q_plot',
           'RI_couple',
           'RRI_2D',
           'scattering_phase',
           'response_surface',
           'mie_contribution',
           'fRH_curves',
           ]

mapping_dic: dict[str, dict] = {'AS': {'m': 1.53 + 0j, 'density': 1.73, 'label': fr'$NH_{4}NO_{3}$', 'color': '#A65E58'},
               'AN': {'m': 1.55 + 0j, 'density': 1.77, 'label': fr'$(NH_{4})_{2}SO_{4}$', 'color': '#A5BF6B'},
               'OM': {'m': 1.54 + 0j, 'density': 1.40, 'label': 'OM', 'color': '#F2BF5E'},
               'Soil': {'m': 1.56 + 0.01j, 'density': 2.60, 'label': 'Soil', 'color': '#3F83BF'},
               'SS': {'m': 1.54 + 0j, 'density': 1.90, 'label': 'SS', 'color': '#B777C2'},
               'BC': {'m': 1.80 + 0.54j, 'density': 1.50, 'label': 'BC', 'color': '#D1CFCB'},
               'Water': {'m': 1.333 + 0j, 'density': 1.00, 'label': 'Water', 'color': '#96c8e6'}}


@set_figure
def mie_efficiency(species: Literal["AS", "AN", "OM", "Soil", "SS", "BC", "Water"] | list[
    Literal["AS", "AN", "OM", "Soil", "SS", "BC", "Water"]],
           x: Literal["dp", "sp"] = 'dp',
           y: Literal["Q", "MEE"] = "Q",
           mode: Literal["ext", "sca", "abs"] = 'ext',
           ax: Axes | None = None,
           **kwargs) -> tuple[Figure, Axes]:
    """
    Generate a plot showing optical efficiency or mass optical efficiency for different particle species.

    Parameters
    ----------
    species : Union[Literal["AS", "AN", "OM", "Soil", "SS", "BC", "Water"], list[Literal["AS", "AN", "OM", "Soil", "SS", "BC", "Water"]]]
        The particle species or list of particle species to plot. Valid species include 'AS' (Ammonium Sulfate),
        'AN' (Ammonium Nitrate), 'OM' (Organic Matter), 'Soil', 'SS' (Sea Salt), 'BC' (Black Carbon), and 'Water'.

    x : Literal["dp", "sp"], optional
        The x-axis parameter. 'dp' represents particle diameter, and 'sp' represents size parameter (alpha).
        Default is 'dp'.

    y : Literal["Q", "MEE"], optional
        The y-axis parameter. 'Q' represents optical efficiency (Q_ext, Q_sca, Q_abs), and 'MEE' represents
        mass optical efficiency (MEE, MSE, MAE). Default is 'Q'.

    mode : Literal["ext", "sca", "abs"], optional
        The mode of efficiency to plot. 'ext' for extinction efficiency, 'sca' for scattering efficiency,
        and 'abs' for absorption efficiency. Default is 'ext'.

    ax : Axes, optional
        Existing axes to draw into.

    **kwargs
        Additional keyword arguments to pass to the plot function.

    Returns
    -------
    fig, ax

    Examples
    --------
    Old name: ``Q_plot`` (still works).

    >>> mie_efficiency('AS', x='dp', y='Q', mode='ext')
    >>> mie_efficiency(['AS', 'AN'], x='sp', y='MEE')
    """
    dp = np.geomspace(10, 10000, 2000)

    mode_mapping = {'ext': 0, 'sca': 1, 'abs': 2}

    xlabel_mapping = {'dp': 'Particle Diameter (nm)',
                      'sp': 'Size parameter (\\alpha)'}

    ylabel_mapping = {'Q': {'ext': r'$Extinction\ efficiency\ (Q_{ext})$',
                            'sca': r'$Scattering\ efficiency\ (Q_{sca})$',
                            'abs': r'$Absorption\ efficiency\ (Q_{abs})$'},
                      'MEE': {'ext': r'$MEE\ (m^{2}/g)$',
                              'sca': r'$MSE\ (m^{2}/g)$',
                              'abs': r'$MAE\ (m^{2}/g)$'}}

    typ = mode_mapping.get(mode, None)
    xlabel = xlabel_mapping.get(x, None)
    ylabel: Any = ylabel_mapping.get(y, {}).get(mode, None)

    fig, ax = plt.subplots(**kwargs.get('fig_kws', {})) if ax is None else (ax.get_figure(), ax)

    if x == "sp":
        size_para = math.pi * dp.copy() / 550
        dp_ = size_para

    else:
        ax.set_xscale('log')
        dp_ = dp.copy()

    if isinstance(species, list):
        for i, specie in enumerate(species):
            label = mapping_dic[specie].get('label', None)
            color = mapping_dic[specie].get('color', None)

            mapping_dic[specie]['Q'] = Mie_Q(mapping_dic[specie]['m'], 550, dp)
            mapping_dic[specie]['MEE'] = Mie_MEE(mapping_dic[specie]['m'], 550, dp, mapping_dic[specie]['density'])

            ax.plot(dp_, mapping_dic[specie][f'{y}'][typ], color=color, label=label, alpha=1, lw=2)

    else:
        legend_label = {'Q': [r'$\bf Q_{{ext}}$', r'$\bf Q_{{scat}}$', r'$\bf Q_{{abs}}$'],
                        'MEE': [r'$\bf MEE$', r'$\bf MSE$', r'$\bf MAE$']}

        ylabel_all = {'Q': r'$\bf Optical\ efficiency\ (Q_{{ext, sca, abs}})$',
                      'MEE': r'$\bf Mass\ Optical\ Efficiency\ (m^2/g)$'}

        legend = legend_label[y]
        ylabel = ylabel_all.get(y, None)

        mapping_dic[species]['Q'] = Mie_Q(mapping_dic[species]['m'], 550, dp)
        mapping_dic[species]['MEE'] = Mie_MEE(mapping_dic[species]['m'], 550, dp, mapping_dic[species]['density'])

        ax.plot(dp_, mapping_dic[species][f'{y}'][0], color='b', label=legend[0])
        ax.plot(dp_, mapping_dic[species][f'{y}'][1], color='g', label=legend[1])
        ax.plot(dp_, mapping_dic[species][f'{y}'][2], color='r', label=legend[2])
        ax.text(0.04, 0.92, mapping_dic[species]['label'], transform=ax.transAxes, weight='bold')

    ax.set(xlim=(np.min(dp), np.max(dp)), ylim=(0, None), xlabel=xlabel, ylabel=ylabel)
    ax.grid(color='k', axis='x', which='major', linestyle='dashdot', linewidth=0.4, alpha=0.4)
    ax.legend(loc='best', prop={'weight': 'bold'})

    return fig, ax


@set_figure(figsize=(9, 4))
def imaginary_index_effect(fig: FigureBase | None = None, **kwargs) -> tuple[FigureBase, Any]:
    """
    Generate a plot to test the influence of imaginary parts on scattering and absorption efficiencies.

    Parameters
    ----------
    fig : Figure or SubFigure, optional
        Where to put the two panels, e.g. one of ``fig.subfigures(...)``;
        default a new figure.
    **kwargs
        Additional keyword arguments to pass to the plot function.

    Returns
    -------
    fig, (ax1, ax2)

    Examples
    --------
    Old name: ``RI_couple`` (still works).

    >>> fig, (ax1, ax2) = imaginary_index_effect()
    """
    dp = np.geomspace(10, 10000, 5000)

    a = Mie_Q(1.50 + 0.01j, 550, dp)
    b = Mie_Q(1.50 + 0.1j, 550, dp)
    c = Mie_Q(1.50 + 0.5j, 550, dp)

    fig = fig if fig is not None else plt.figure()
    ax = fig.subplots(1, 2)
    fig.subplots_adjust(right=0.9, wspace=0.4)
    (ax1, ax2) = ax
    size_para = math.pi * dp / 550

    ax1.plot(size_para, a[1], 'k-', alpha=1, label=r'$\bf\ k\ =\ 0.01$')
    ax1.plot(size_para, b[1], 'b-', alpha=1, label=r'$\bf\ k\ =\ 0.10$')
    ax1.plot(size_para, c[1], 'g-', alpha=1, label=r'$\bf\ k\ =\ 0.50$')
    ax1.legend()

    ax1.set_xlim(0, size_para[-1])
    ax1.set_ylim(0, None)
    ax1.set_xlabel(r'$\bf Size\ parameter\ (\alpha)$')
    ax1.set_ylabel(r'$\bf Scattering\ efficiency\ (Q_{{scat}})$')

    ax2.plot(size_para, a[2], 'k-', alpha=1, label=r'$\bf\ k\ =\ 0.01$')
    ax2.plot(size_para, b[2], 'b-', alpha=1, label=r'$\bf\ k\ =\ 0.10$')
    ax2.plot(size_para, c[2], 'g-', alpha=1, label=r'$\bf\ k\ =\ 0.50$')
    ax2.legend()

    ax2.set_xlim(0, size_para[-1])
    ax2.set_ylim(0, None)
    ax2.set_xlabel(r'$\bf Size\ parameter\ (\alpha)$')
    ax2.set_ylabel(r'$\bf Absorption\ efficiency\ (Q_{{abs}})$')

    fig.suptitle(r'$\bf n\ =\ 1.50 $')

    return fig, ax


@set_figure
def refractive_index_map(mode: Literal["ext", "sca", "abs"] = 'ext',
           dp: float | list[float] | tuple[float, ...] = (400, 550, 700),
           num: int = 100,
           fig: FigureBase | None = None,
           **kwargs) -> tuple[FigureBase, np.ndarray]:
    """
    Generate a 2D plot of scattering efficiency (Q) against real and imaginary parts of the refractive index.

    Parameters
    ----------
    mode : {'ext', 'sca', 'abs'}, optional
        The mode of scattering efficiency to plot:
        - 'ext' for extinction efficiency (Q_ext)
        - 'sca' for scattering efficiency (Q_sca)
        - 'abs' for absorption efficiency (Q_abs)
        Default is 'ext'.

    dp : float or list of float, default (400, 550, 700)
        Particle diameters (nm), one panel each, side by side.

    num : int, default 100
        Grid points along each of n and k; the cost grows as ``num²`` Mie
        calculations per panel.

    fig : Figure or SubFigure, optional
        Where to put the panels; default a new figure.

    **kwargs
        Additional keyword arguments to pass to the plot function.

    Returns
    -------
    fig, axes
        One axes per diameter.

    Examples
    --------
    Old name: ``RRI_2D`` (still works).

    >>> refractive_index_map(mode='sca', dp=[300, 600])
    """
    mode_mapping = {'ext': 0, 'sca': 1, 'abs': 2}

    if mode not in mode_mapping:
        raise ValueError(f"mode must be one of {sorted(mode_mapping)}, got {mode!r}")
    typ = mode_mapping[mode]

    diameters = np.atleast_1d(dp)
    fig = fig if fig is not None else plt.figure(figsize=(3.6 * len(diameters), 3.2))
    axes = np.atleast_1d(fig.subplots(1, len(diameters)))

    RRI = np.linspace(1.3, 2, num)
    IRI = np.linspace(0, 0.7, num)
    for ax, dp in zip(axes, diameters):
        arr = np.zeros((RRI.size, IRI.size))

        for i, I_RI in enumerate(IRI):
            for j, R_RI in enumerate(RRI):
                arr[i, j] = np.asarray(Mie_Q(R_RI + 1j * I_RI, 550, np.array([dp]))[typ]).ravel()[0]

        ax.set_title(fr'$\bf dp\ = {dp}\ nm$', )
        ax.set_xlabel(r'$\bf Real\ part\ (n)$', )
        ax.set_ylabel(r'$\bf Imaginary\ part\ (k)$', )

        im = ax.imshow(arr, extent=(1.3, 2, 0, 0.7), cmap='jet', origin='lower')
        color_bar = ax.figure.colorbar(im, ax=ax, extend='both')
        color_bar.set_label(label=fr'$\bf Q_{{{mode}}}$')

    return fig, axes


@set_figure
def scattering_phase(m: complex = 1.55 + 0.01j,
                     wave: float = 600,
                     dp: float = 200,
                     ax: Axes | None = None) -> tuple[Figure, Axes]:
    """
    Generate a polar plot to visualize the scattering phase function.

    Parameters
    ----------
    m : complex, optional
        The complex refractive index of the scattering medium. Default is 1.55 + 0.01j.
    wave : float, optional
        The wavelength of the incident light in nanometers. Default is 600 nm.
    dp : float, optional
        The particle diameter in nanometers. Default is 200 nm.
    ax : Axes, optional
        Existing **polar** axes, e.g. ``fig.add_subplot(projection='polar')``.

    Returns
    -------
    fig, ax

    Examples
    --------
    Example usage of the scattering_phase function:

    >>> ax = scattering_phase(m=1.55 + 0.01j, wave=600, dp=200)
    """
    theta, _SL, _SR, _SU = ScatteringFunction(m, wave, dp)

    SL = np.append(_SL, _SL[::-1])
    SR = np.append(_SR, _SR[::-1])
    SU = np.append(_SU, _SU[::-1])

    angles = ['0', '60', '120', '180', '240', '300']

    fig: Any      # Figure, or the SubFigure an existing `ax` lives in
    if ax is None:
        fig, ax = plt.subplots(subplot_kw={'projection': 'polar'})
    else:
        require_projection(ax, 'polar', 'scattering_phase')
        fig = ax.get_figure()

    theta = np.linspace(0, 2 * np.pi, len(SL))

    ax.set_thetagrids(range(0, 360, int(360 / len(angles))), angles)  # type: ignore[attr-defined]  # polar axes

    ax.plot(theta, SL, '-', linewidth=2, color='#115162', label='SL')
    ax.fill(theta, SL, '#afe0f5', alpha=0.5)
    ax.plot(theta, SR, '-', linewidth=2, color='#7FAE80', label='SR')
    ax.fill(theta, SR, '#b5e6c5', alpha=0.5)
    ax.plot(theta, SU, '-', linewidth=2, color='#621129', label='SU')
    ax.fill(theta, SU, '#f5afbd', alpha=0.5)

    ax.legend(loc='best', bbox_to_anchor=(1, 0, 0.2, 1), prop={'weight': 'bold'})
    ax.set_title(r'$\bf Scattering\ phase\ function$')

    return fig, ax


@set_figure
def response_surface(real_range=(1.33, 1.7),
                     gmd_range=(10, 500),
                     num=50,
                     ax: Axes | None = None,
                     **kwargs) -> tuple[Figure, Axes]:
    """
    Generate a response surface plot for sensitivity tests of extinction based on Mie scattering.

    Parameters
    ----------
    real_range : tuple, optional
        The range of real part (refractive index) values for sensitivity testing. Default is (1.33, 1.7).

    gmd_range : tuple, optional
        The range of geometric mean diameter (GMD) values for sensitivity testing. Default is (60, 400).

    num : int, optional
        The number of points to generate within the specified ranges. Default is 50.

    ax : Axes, optional
        Existing **3-D** axes, e.g. ``fig.add_subplot(projection='3d')``.

    **kwargs
        Additional keyword arguments to pass to the plot function.

    Returns
    -------
    fig, ax

    Examples
    --------
    Example usage of the response_surface function:

    >>> response_surface(real_range=(1.4, 1.6), gmd_range=(100, 300), num=30, xlabel='Real Part (n)',
    ...                  ylabel='GMD (nm)', zlabel='Extinction (1/Mm)', title='Sensitivity Tests of Extinction')
    """

    def function(RI, GMD) -> np.ndarray:
        Z = np.zeros_like(RI)  # 使用 np.zeros_like 可以確保 Z 和 RI 具有相同的形狀

        for i in range(RI.shape[0]):
            for j in range(RI.shape[1]):
                _RI, _GMD = RI[i, j], GMD[i, j]
                # bulk extinction of a lognormal mode (GSD 2, 1e6 #/cm³) at 550 nm
                Z[i, j] = mie_lognormal(_RI, 550, geo_mean=_GMD, geo_std=2.0)['ext']

        return Z

    # 假設 RI、GSD、GMD
    RI = np.linspace(real_range[0], real_range[1], num)
    GMD = np.linspace(gmd_range[0], gmd_range[1], num)

    # 建立三維 meshgrid
    real, gmd = np.meshgrid(RI, GMD, indexing='xy')

    # Result
    ext = function(real, gmd)

    # plot
    fig: Any
    if ax is None:
        fig, ax = plt.subplots(subplot_kw={"projection": "3d"})
    else:
        require_projection(ax, '3d', 'response_surface')
        fig = ax.get_figure()
    ax3d: Any = ax      # an Axes3D; matplotlib's stubs type `ax` as a plain Axes
    ax3d.plot_surface(real, gmd, ext, rstride=1, cstride=1, cmap=plt.get_cmap('jet'), edgecolor='none')

    ax3d.set(xlabel='Real part (n)', ylabel='GMD (nm)', zlabel=Unit('Extinction'),
           title='Sensitive tests of extinction')

    ax3d.zaxis.get_offset_text().set_visible(False)
    exponent = math.floor(math.log10(np.max(ext)))
    ax3d.text(ax3d.get_xlim()[1] * 1.01, ax3d.get_ylim()[1], ax3d.get_zlim()[1] * 1.1, s=fr'${{\times}}\ 10^{exponent}$')
    ax3d.ticklabel_format(style='sci', axis='z', scilimits=(0, 0), useOffset=False)

    return fig, ax


@set_figure(figsize=(6, 6))
def mie_contribution(m: complex = 1.8 + 0.1j,
                     wavelengths: float | list[float] = 550,
                     *,
                     geo_mean: float = 140,
                     geo_std: float = 1.95,
                     total_number: float | None = None,
                     total_volume: float | None = None,
                     total_mass: float | None = None,
                     density: float | None = None,
                     mode: str = 'number',
                     dp_range: tuple = (5, 10000),
                     n_bins: int = 500,
                     fig: FigureBase | None = None,
                     **kwargs) -> tuple[FigureBase, tuple[Axes, Axes]]:
    """Which particle sizes of a lognormal mode produce its scattering and absorption.

    Top panel: the mode as dN/dlogDp (left axis) and dV/dlogDp (right axis).
    Bottom panel: per-size contributions dσ_sca/dlogDp and dσ_abs/dlogDp
    (Mm⁻¹) for each wavelength, the integrated σ_sca / σ_abs in the legend.
    The area under each lower curve is the bulk coefficient
    :func:`AeroViz.optical.mie_lognormal` returns for the same inputs.

    Parameters
    ----------
    m : complex
        Refractive index ``n + ik``.
    wavelengths : float or list of float
        Wavelength(s) in nm; several wavelengths share colours and differ in
        line style.
    geo_mean, geo_std, total_number, total_volume, total_mass, density, mode
        The lognormal mode, exactly as :func:`generate_lognormal_psd` takes it
        (amount by number, volume or mass + density; ``mode='volume'`` reads
        ``geo_mean`` as the volume-mode median).
    dp_range, n_bins
        Diameter grid (nm).
    fig : Figure or SubFigure, optional
        Where to put the two panels, e.g. one of ``fig.subfigures(...)``;
        default a new figure.

    Returns
    -------
    fig, (ax_psd, ax_sigma)
    """
    dp, ndp = generate_lognormal_psd(geo_mean, geo_std, total_number, dp_range, n_bins,
                                     total_volume=total_volume, total_mass=total_mass,
                                     density=density, mode=mode)
    dvdlogdp = ndp * np.pi / 6 * (dp / 1000) ** 3          # µm³/cm³ per logDp

    fig = fig if fig is not None else plt.figure()
    ax1, ax2 = fig.subplots(2, 1, sharex=True)

    ax1.plot(dp, ndp, color='k', lw=1.5, label=r'$dN/d\log D_p$')
    ax1.set(ylabel=r'$dN/d\log D_p\ (\#/cm^3)$', ylim=(0, None))
    ax1b = ax1.twinx()
    ax1b.plot(dp, dvdlogdp, color='tab:gray', lw=1.2, ls='--', label=r'$dV/d\log D_p$')
    ax1b.set(ylabel=r'$dV/d\log D_p\ (\mu m^3/cm^3)$', ylim=(0, None))
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1b.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc='upper left', frameon=False)

    wl_list = [float(w) for w in np.atleast_1d(wavelengths)]
    styles = ['-', '--', ':', '-.']
    for i, wl in enumerate(wl_list):
        dist = calculate_extinction_distribution(m, wl, dp, ndp)
        sca, ab = np.atleast_2d(dist['sca'])[0], np.atleast_2d(dist['abs'])[0]
        s_tot = float(_integrate_psd(sca[None, :], dp)[0])
        a_tot = float(_integrate_psd(ab[None, :], dp)[0])
        ls = styles[i % len(styles)]
        tag = f' @ {wl:g} nm' if len(wl_list) > 1 else ''
        ax2.plot(dp, sca, color='b', ls=ls, lw=1.5,
                 label=fr'$d\sigma_{{sca}}/d\log D_p${tag}: $\sigma_{{sca}}$ = {s_tot:.1f} Mm$^{{-1}}$')
        ax2.plot(dp, ab, color='r', ls=ls, lw=1.5,
                 label=fr'$d\sigma_{{abs}}/d\log D_p${tag}: $\sigma_{{abs}}$ = {a_tot:.1f} Mm$^{{-1}}$')

    ax2.set(xscale='log', xlim=(dp.min(), dp.max()), ylim=(0, None),
            xlabel='Particle Diameter (nm)', ylabel=r'$d\sigma/d\log D_p\ (Mm^{-1})$')
    ax2.legend(loc='upper left', frameon=False)
    for ax in (ax1, ax2):
        ax.grid(color='k', axis='x', which='major', linestyle='dashdot', linewidth=0.4, alpha=0.4)

    title = kwargs.get('title', fr'm = {m.real:g} + {m.imag:g}i, $\sigma_g$ = {geo_std:g}')
    ax1.set_title(title)

    return fig, (ax1, ax2)


_FRH_CURVES = {'fRH': ('k', 'original'),
               'fRHs': ('g', 'small mode'),
               'fRHl': ('r', 'large mode'),
               'fRHSS': ('b', 'sea salt')}


@set_figure(figsize=(4, 4))
def fRH_curves(curves: list[str] | None = None, ax: Axes | None = None, **kwargs) -> tuple[Figure, Axes]:
    """Plot the IMPROVE hygroscopic growth curves f(RH) that ``improve()`` uses.

    The tables are the ones shipped with AeroViz (RH 1–95 %): the original
    IMPROVE f(RH), the revised small- and large-mode curves for sulfate /
    nitrate, and the sea-salt curve.

    Parameters
    ----------
    curves : list of str, optional
        Subset of ``'fRH'``, ``'fRHs'``, ``'fRHl'``, ``'fRHSS'``. Default: all four.
    ax : Axes, optional
        Existing axes to draw into.
    **kwargs
        ``xlim``, ``ylim``, ``title``, ``fig_kws``.

    Returns
    -------
    fig, ax

    Examples
    --------
    >>> from AeroViz import plot
    >>> plot.optical.fRH_curves()
    """
    curves = list(curves or _FRH_CURVES)
    unknown = [c for c in curves if c not in _FRH_CURVES]
    if unknown:
        raise ValueError(f"fRH_curves: unknown curves {unknown}; choose from {list(_FRH_CURVES)}")

    with open(Path(__file__).parents[1] / 'utils' / 'fRH.json', encoding='utf-8') as f:
        table = json.load(f)

    fig, ax = plt.subplots(**kwargs.get('fig_kws', {})) if ax is None else (ax.get_figure(), ax)
    for name in curves:
        rh = np.array([float(k) for k in table[name]])
        val = np.array(list(table[name].values()), dtype=float)
        order = np.argsort(rh)
        color, desc = _FRH_CURVES[name]
        ax.plot(rh[order], val[order], '-o', color=color, ms=2, label=f'$f(RH)$ {desc}')

    ax.set(xlim=kwargs.get('xlim', (0, 100)), ylim=kwargs.get('ylim', (1, None)),
           xlabel='RH (%)', ylabel='$f(RH)$', title=kwargs.get('title', 'Hygroscopic growth factor'))
    ax.grid(axis='y', color='gray', linestyle='dashed', linewidth=0.4, alpha=0.4)
    ax.legend(frameon=False)

    return fig, ax


# old names, kept working
Q_plot = mie_efficiency
RI_couple = imaginary_index_effect
RRI_2D = refractive_index_map
