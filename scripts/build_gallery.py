"""Draw the gallery figures in docs/assets/gallery/ from the bundled dataset.

    python scripts/build_gallery.py [output_dir]

Each figure is one call a reader can copy from docs/gallery.md; this script is
where those calls are run, so the pictures and the code next to them stay the
same thing. Needs the ``plot`` extra.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

from AeroViz import DataBase, plot  # noqa: E402

DPI = 110


def figures(df) -> dict:
    """Name -> a function that draws the figure and returns it."""
    return {
        'linear_regression': lambda: plot.linear_regression(
            df, x='PM2.5', y=['Extinction', 'Scattering', 'Absorption'])[0],
        'timeseries': lambda: plot.timeseries(
            df, y=['Extinction', 'Scattering'], color=[None, None], style=['line', 'line'],
            times=('2021-02-01', '2021-03-31'), ylim=[0, None], ylim2=[0, None], rolling=50)[0],
        'timeseries_scatter': lambda: plot.timeseries(
            df, y='WS', color='WD', style='scatter', times=('2021-02-01', '2021-03-31'),
            scatter_kws=dict(cmap='hsv'), cbar_kws=dict(ticks=[0, 90, 180, 270, 360]), ylim=[0, None])[0],
        'box': lambda: plot.box(df, x='RH', y='Extinction', x_bins=[0, 50, 60, 70, 80, 90, 100])[0],
        'diurnal_pattern': lambda: plot.diurnal_pattern(df, y='PM2.5')[0],
    }


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    df = DataBase(load_data=True)
    for name, draw in figures(df).items():
        fig = draw()
        fig.savefig(out / f'{name}.png', dpi=DPI, bbox_inches='tight')
        plt.close('all')
        print(f'{name}.png')


if __name__ == '__main__':
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / 'docs' / 'assets' / 'gallery')
