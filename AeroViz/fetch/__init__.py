"""Client for the AeroViz lab data API: every dataset the server lists, as pandas DataFrames.

Members of the lab create a personal key on the website (Data Center → Data API)
after their access is approved; see ``docs/guide/fetch.md``.

    from AeroViz.fetch import Client
    df = Client().get('timeseries', station='FS', instrument='AE33', variables=['bc_880nm'],
                      start='2025-01-01', end='2025-12-31')

Not imported by ``import AeroViz`` — import it explicitly.
"""
from .client import Client, Dataset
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
    'Dataset',
    'FetchError',
    'RateLimited',
    'ServerError',
]
