"""The demo data that ships with the package, and the loader it replaced."""
import warnings
from pathlib import Path

from pandas import DataFrame, read_csv

_DATA_DIR = Path(__file__).resolve().parent.parent / 'data'
_NA_VALUES = ('E', 'F', '-', '_', '#', '*')


def _read(path: Path) -> DataFrame:
    return read_csv(path, na_values=_NA_VALUES, index_col=0, parse_dates=True, low_memory=False)


def load_demo() -> DataFrame:
    """Return the bundled hourly demo data as a DataFrame.

    Two months of hourly aerosol chemistry, optics, gases and meteorology
    (2021-02-01 to 2021-03-31, 1416 rows), indexed by time. It is what the
    examples in the documentation are run on.

    Examples
    --------
    >>> from AeroViz import load_demo
    >>> df = load_demo()
    >>> df[['PM2.5', 'Extinction']].describe()
    """
    return _read(_DATA_DIR / 'DEFAULT_DATA.csv')


def load_demo_psd() -> DataFrame:
    """Return the bundled demo particle number size distribution.

    One row per hour over the same period as `load_demo`, one column per
    diameter (nm), values in dN/dlogDp.

    Examples
    --------
    >>> from AeroViz import load_demo_psd, plot
    >>> plot.distribution.log_probability(load_demo_psd(), weighting='volume')
    """
    return _read(_DATA_DIR / 'DEFAULT_PNSD_DATA.csv')


class DataBase:
    """Deprecated: use `load_demo`, `load_demo_psd` or ``pandas.read_csv``.

    ``DataBase(...)`` never built a ``DataBase``; it returned a DataFrame.
    The three things it did now have their own names:

    ==============================  =========================================
    ``DataBase(load_data=True)``    ``load_demo()``
    ``DataBase(load_PSD=True)``     ``load_demo_psd()``
    ``DataBase(path)``              ``pandas.read_csv(path, index_col=0,
                                    parse_dates=True)``
    ==============================  =========================================

    The old calls still work and warn; they are removed in 0.8.0.
    """

    def __new__(cls,  # a factory: returns a DataFrame, not an instance
                file_path: Path | str | None = None,
                load_data: bool = False,
                load_PSD: bool = False) -> DataFrame:
        if file_path is not None:
            new = 'pandas.read_csv(path, index_col=0, parse_dates=True)'
        elif load_data and not load_PSD:
            new = 'load_demo()'
        elif load_PSD and not load_data:
            new = 'load_demo_psd()'
        else:
            raise ValueError("DataBase needs a file path, or exactly one of load_data=True / load_PSD=True.")

        warnings.warn(f"DataBase is deprecated and will be removed in 0.8.0; use {new} instead.",
                      DeprecationWarning, stacklevel=2)

        if file_path is not None:
            path = Path(file_path).expanduser()
            if not path.is_file():
                raise FileNotFoundError(f"DataBase: no such file: {path}")
            return _read(path)
        return load_demo() if load_data else load_demo_psd()
