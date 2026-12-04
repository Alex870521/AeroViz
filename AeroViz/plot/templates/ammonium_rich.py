import matplotlib.pyplot as plt
from matplotlib.pyplot import Figure, Axes
from pandas import DataFrame

from AeroViz.plot.utils import set_figure, Unit


@set_figure(figsize=(5, 4))
def ammonium_rich(df: DataFrame,
                  ax: Axes | None = None,
                  **kwargs
                  ) -> tuple[Figure, Axes]:
    """Ammonium-rich vs. ammonium-poor: measured NH₄⁺ against the NH₄⁺ needed
    to neutralise NO₃⁻ and SO₄²⁻ (all in mole m⁻³), coloured by PM2.5.

    Points above the 1:1 line have more ammonium than sulfate and nitrate can
    take up.

    Parameters
    ----------
    df : DataFrame
        Columns ``NH4+``, ``SO42-``, ``NO3-`` (µg/m³) and ``PM2.5``.
    ax : Axes, optional
        Existing axes to draw into.
    **kwargs
        ``title``, ``fig_kws``.

    Returns
    -------
    fig, ax
    """
    df = df[['NH4+', 'SO42-', 'NO3-', 'PM2.5']].dropna().copy().div([18, 96, 62, 1])
    df['required_ammonium'] = df['NO3-'] + 2 * df['SO42-']

    fig, ax = plt.subplots(**kwargs.get('fig_kws', {})) if ax is None else (ax.get_figure(), ax)

    scatter = ax.scatter(df['required_ammonium'].to_numpy(), df['NH4+'].to_numpy(), c=df['PM2.5'].to_numpy(),
                         vmin=0, vmax=70, cmap='jet', marker='o', s=10, alpha=1)

    ax.axline((0, 0), slope=1., color='k', lw=2, ls='--', alpha=0.5, label='1:1')
    ax.text(0.97, 0.97, r'$\bf 1:1\ Line$', color='k', ha='right', va='top', transform=ax.transAxes)

    ax.set(xlim=(0, 1.2),
           ylim=(0, 1.2),
           xlabel=r'$\bf NO_{3}^{-}\ +\ 2\ \times\ SO_{4}^{2-}\ (mole\ m^{-3})$',
           ylabel=r'$\bf NH_{4}^{+}\ (mole\ m^{-3})$',
           title=kwargs.get('title', ''))

    color_bar = ax.figure.colorbar(scatter, ax=ax, label=Unit('PM2.5'), extend='both')

    return fig, ax
