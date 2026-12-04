import matplotlib.pyplot as plt
from matplotlib.figure import FigureBase
from matplotlib.pyplot import Figure, Axes
from pandas import DataFrame

from AeroViz.plot.timeseries.timeseries import timeseries
from AeroViz.plot.utils import set_figure


@set_figure
def timeseries_template(df: DataFrame, fig: FigureBase | None = None) -> tuple[Figure, Axes]:
    """Five stacked panels for an overview of a campaign.

    Extinction / scattering / absorption; temperature and RH; wind speed
    coloured by direction; ventilation coefficient coloured by PBLH; PM2.5
    coloured by PM1/PM2.5.

    Parameters
    ----------
    df : DataFrame
        Time-indexed, with columns ``Extinction``, ``Scattering``,
        ``Absorption``, ``AT``, ``RH``, ``WS``, ``WD``, ``VC``, ``PBLH``,
        ``PM2.5``, ``PM1/PM25`` (the demo data has them all).
    fig : Figure or SubFigure, optional
        Where to put the panels; default a new figure whose width grows with
        the record length.

    Returns
    -------
    fig, axes
    """
    fig = fig if fig is not None else plt.figure(figsize=(max(len(df.index) * 0.01, 6), 4))
    ax = fig.subplots(5, 1)
    (ax1, ax2, ax3, ax4, ax5) = ax

    timeseries(df,
               y=['Extinction', 'Scattering', 'Absorption'],
               rolling=30,
               ax=ax1,
               ylabel='Coefficient',
               ylim=[0., None],
               set_xaxis_visible=False,
               legend_ncol=3,
               )

    # Temp, RH
    timeseries(df,
               y='AT',
               y2='RH',
               rolling=30,
               ax=ax2,
               ax_plot_kws=dict(color='r'),
               ax2_plot_kws=dict(color='b'),
               ylim=[10, 30],
               ylim2=[20, 100],
               set_xaxis_visible=False,
               legend_ncol=2,
               )

    timeseries(df, y='WS', color='WD', style='scatter', ax=ax3, scatter_kws=dict(cmap='hsv'),
               cbar_kws=dict(ticks=[0, 90, 180, 270, 360]),
               ylim=[0, None], set_xaxis_visible=False)

    timeseries(df, y='VC', color='PBLH', style='bar', ax=ax4, bar_kws=dict(cmap='Blues'), set_xaxis_visible=False,
               ylim=[0, 5000])

    timeseries(df, y='PM2.5', color='PM1/PM25', style='scatter', ax=ax5, ylim=[0, None])

    return fig, ax
