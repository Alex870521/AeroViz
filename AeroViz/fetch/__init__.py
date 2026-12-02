"""Client for the AeroViz lab data API: hourly station data as pandas DataFrames.

Members of the lab create a personal key on the website (Data Center → Data API)
after their access is approved; see ``docs/guide/fetch.md``.

    from AeroViz.fetch import Client
    df = Client().timeseries('FS', 'AE33', ['bc_880nm'], start='2025-01-01', end='2025-12-31')

Not imported by ``import AeroViz`` — import it explicitly.
"""
from .client import Client
from .errors import (
    AuthError,
    BadRequest,
    ConnectionFailed,
    DataNote,
    FetchError,
    RateLimited,
    ServerError,
)

__all__ = [
    'AuthError',
    'BadRequest',
    'Client',
    'ConnectionFailed',
    'DataNote',
    'FetchError',
    'RateLimited',
    'ServerError',
]
