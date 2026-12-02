"""Client for the lab data API.

It only calls the API and shapes the answer into DataFrames: variable names,
permissions and limits are all decided by the server, so a server-side change
does not need a release here. The one exception is the per-request day limit,
used to split long ranges.
"""
from __future__ import annotations

import io
import logging
import os
import time
import warnings
from datetime import date, datetime, timedelta

import pandas as pd
import requests

from .errors import (
    AuthError,
    BadRequest,
    ConnectionFailed,
    DataNote,
    FetchError,
    RateLimited,
    ServerError,
)

API_PATH = '/api/v2/dataset'
TIMEZONE = 'Asia/Taipei'
MAX_DAYS = 366          # server's per-request limit for CSV
MAX_RETRIES = 3         # retries on 429
MAX_WAIT = 120          # do not retry when the server asks to wait longer (e.g. a daily cap)

log = logging.getLogger(__name__)


class Client:
    """Data API client.

    ``api_key`` defaults to the environment variable ``AEROVIZ_API_KEY`` and
    ``base_url`` to ``AEROVIZ_API_URL`` — the website's root address only.
    """

    def __init__(self, api_key: str | None = None, base_url: str | None = None, *,
                 timeout: float = 60, session=None):
        key = (api_key or os.environ.get('AEROVIZ_API_KEY', '')).strip()
        url = (base_url or os.environ.get('AEROVIZ_API_URL', '')).strip().rstrip('/')
        if not key:
            raise ValueError('no API key: set AEROVIZ_API_KEY or pass api_key')
        # Reject here: otherwise the requests error message prints the whole key
        if not key.isascii() or any(c.isspace() for c in key):
            raise ValueError('the API key contains whitespace or non-ASCII characters; check what was pasted')
        if not url.startswith(('http://', 'https://')):
            raise ValueError('no API URL: set AEROVIZ_API_URL or pass base_url (starting with http:// or https://)')
        self.base_url = url
        self.timeout = timeout
        self._headers = {'X-API-Key': key}
        self._session = session or requests.Session()
        self._sleep = time.sleep

    def __repr__(self) -> str:
        return f'Client(base_url={self.base_url!r})'

    # ── queries ─────────────────────────────────────────────

    def stations(self) -> pd.DataFrame:
        """Stations and the instruments ever deployed at each, indexed by station code."""
        df = pd.DataFrame(self._json('stations', {}))
        return df.set_index('station_code') if len(df) else df

    def variables(self, station: str, instrument: str | None = None) -> pd.DataFrame:
        """Variables available at a station. Usage notes are in ``.attrs['notes']``."""
        params = {'station': station}
        if instrument is not None:
            params['instrument'] = instrument
        data = self._json('variables', params)
        df = pd.DataFrame(data['variables'])
        if len(df):
            df['wavelength_nm'] = df['wavelength_nm'].astype('Int64')
            for column in ('first_time', 'last_time'):
                df[column] = pd.to_datetime(df[column], utc=True).dt.tz_convert(TIMEZONE)
        df.attrs = {'station': station, 'time_label': data['time_label'], 'notes': data['notes']}
        return df

    def timeseries(self, station: str, instrument: str, variables=None, *, start, end,
                   tz_aware: bool = True) -> pd.DataFrame:
        """Hourly data, indexed in Taipei time. ``end`` is inclusive; omit ``variables`` for all of the instrument.

        ``tz_aware=False`` returns the index as plain Taipei wall-clock time (no ``+08:00``);
        ``.attrs['timezone']`` still says ``Asia/Taipei``.

        Ranges longer than the per-request limit are fetched in pieces. Units, the
        meaning of the timestamp and usage notes are in ``.attrs``.
        """
        first, last = _as_date(start, 'start'), _as_date(end, 'end')
        if last < first:
            raise ValueError('end is before start')
        params = {'station': station, 'instrument': instrument, 'format': 'csv'}
        if variables is not None:
            params['variables'] = variables if isinstance(variables, str) else ','.join(variables)

        frames = [self._csv({**params, 'start': a.isoformat(), 'end': b.isoformat()})
                  for a, b in _chunks(first, last)]
        filled = [f for f in frames if len(f)]
        df = pd.concat(filled) if filled else frames[0]
        if not tz_aware:
            df.index = df.index.tz_localize(None)

        meta = self._json('variables', {'station': station, 'instrument': instrument})
        notes = [n for n in meta['notes'] if _applies(n, df.columns, first, last)]
        df.attrs = {
            'station': station, 'instrument': instrument, 'time_label': meta['time_label'],
            'timezone': TIMEZONE,
            'units': {v['name']: v['unit'] for v in meta['variables'] if v['name'] in df.columns},
            'notes': notes,
        }
        for note in notes:
            warnings.warn(f'{station} {instrument}: {note["text"]}', DataNote, stacklevel=2)
        return df

    # ── HTTP ────────────────────────────────────────────────

    def _get(self, endpoint: str, params: dict):
        url = f'{self.base_url}{API_PATH}/{endpoint}'
        for attempt in range(MAX_RETRIES + 1):
            try:
                # Never follow redirects: custom headers would be carried to another host, leaking the key
                r = self._session.get(url, params=params, headers=self._headers,
                                      timeout=self.timeout, allow_redirects=False)
            except requests.RequestException as e:
                raise ConnectionFailed(f'cannot reach {self.base_url}: {e}') from e
            if r.status_code != 429 or attempt == MAX_RETRIES:
                break
            wait = _retry_after(r)
            if wait > MAX_WAIT:
                break
            log.warning('rate limited; retrying in %s s (attempt %s)', wait, attempt + 1)
            self._sleep(wait)
        if r.status_code == 200:
            return r
        kind = {400: BadRequest, 401: AuthError, 403: AuthError, 422: BadRequest, 429: RateLimited}.get(
            r.status_code, ServerError if r.status_code >= 500 else FetchError)
        raise kind(f'{r.status_code}: {_detail(r)}', r.status_code)

    def _json(self, endpoint: str, params: dict):
        r = self._get(endpoint, params)
        try:
            return r.json()
        except ValueError as e:
            raise FetchError('the response is not JSON; check that base_url points at the AeroViz site', r.status_code) from e

    def _csv(self, params: dict) -> pd.DataFrame:
        r = self._get('timeseries', params)
        if not r.headers.get('content-type', '').startswith('text/csv'):
            raise FetchError('the response is not CSV; check that base_url points at the AeroViz site', r.status_code)
        df = pd.read_csv(io.StringIO(r.text), index_col='time').astype('float64')
        df.index = pd.to_datetime(df.index, utc=True).tz_convert(TIMEZONE).rename('time')
        return df


def _as_date(value, name: str) -> date:
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValueError(f'{name} must be YYYY-MM-DD, got {value!r}') from None
    if isinstance(value, datetime):         # pandas.Timestamp too
        if value.time() != datetime.min.time():
            raise ValueError(f'{name} must be a whole day, got {value}')
        return value.date()
    if isinstance(value, date):
        return value
    raise TypeError(f'{name} must be a date or a YYYY-MM-DD string, got {type(value).__name__}')


def _chunks(start: date, end: date):
    """Split an inclusive range into non-overlapping pieces of at most MAX_DAYS days."""
    while start <= end:
        last = min(start + timedelta(days=MAX_DAYS - 1), end)
        yield start, last
        start = last + timedelta(days=1)


def _applies(note: dict, columns, start: date, end: date) -> bool:
    """Whether a note concerns these variables and this period. since / until may give only a month."""
    names = note.get('variables')
    if names and not set(names) & set(columns):
        return False
    since, until = note.get('since'), note.get('until')
    if since and end.isoformat()[:len(since)] < since:
        return False
    return not (until and start.isoformat()[:len(until)] > until)


def _retry_after(response) -> int:
    try:
        seconds = int(response.headers.get('Retry-After', 60))
    except ValueError:
        seconds = 60
    return max(seconds, 1)


def _detail(response) -> str:
    try:
        detail = response.json().get('detail')
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, list):            # FastAPI's 422
        detail = '; '.join(f'{".".join(str(p) for p in d.get("loc", [])[1:])}: {d.get("msg")}' for d in detail)
    return detail or response.text[:200] or 'no detail'
