"""Client for the lab data API.

A generic engine: the server publishes a catalog of datasets (``/datasets``) — each one's
endpoint, parameters, per-request day limit and lookups — and ``/datasets/{name}/meta`` gives
units, timestamp meaning and usage notes for a request. This module only follows that
catalog, so a new dataset or a changed parameter or limit on the server needs no release here.
What it does itself: split long ranges, retry on 429, index in Taipei time, map errors, and keep
data responses on disk for a week (see ``cache.py``) so a re-run script does not fetch them again.
"""
from __future__ import annotations

import functools
import io
import json
import logging
import os
import time
import warnings
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from .cache import DiskCache, default_dir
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
MAX_RETRIES = 3         # retries on 429
MAX_WAIT = 120          # do not retry when the server asks to wait longer (e.g. a daily cap)
_TIME_COLUMNS = ('first_time', 'last_time')
RECENT_DAYS = 7         # requests ending within this many days of today are never cached: data still arrives

log = logging.getLogger(__name__)


class Client:
    """Data API client.

    ``api_key`` defaults to the environment variable ``AEROVIZ_API_KEY`` and
    ``base_url`` to ``AEROVIZ_API_URL`` — the website's root address only.

        client.datasets()                                   # what can be fetched
        ds = client.dataset('supersite')                    # one dataset
        ds.describe()                                       # its parameters
        ds.stations()                                       # its lookups (names come from the server)
        df = ds.get(station='FS', instrument='SMPS', variables='distribution', start='2026-01-01', end='2026-01-31')
        df = client.get('codis', site='467441', start='2026-01-01', end='2026-01-31')
    """

    def __init__(self, api_key: str | None = None, base_url: str | None = None, *,
                 timeout: float = 60, session=None, cache: bool | str | os.PathLike = True) -> None:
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
        self._catalog: dict[str, dict] | None = None
        if cache is True:
            cache = default_dir()
        self._cache = DiskCache(cache) if cache else None

    def __repr__(self) -> str:
        return f'Client(base_url={self.base_url!r})'

    def clear_cache(self) -> int:
        """Delete every cached response (of every site, in this cache folder); return how many."""
        return self._cache.clear() if self._cache else 0

    # ── catalog ─────────────────────────────────────────────

    def datasets(self) -> pd.DataFrame:
        """Every dataset the server offers, indexed by name: title, description and the
        required parameters. Open one with :meth:`dataset`."""
        rows = [{'title': d['title'], 'description': d['description'],
                 'required': [p['name'] for p in d['params'] if p['required']],
                 'lookups': list(d['lookups'])} for d in self._entries().values()]
        return pd.DataFrame(rows, index=pd.Index(list(self._entries()), name='name'))

    def dataset(self, name: str) -> CatalogDataset:
        """One dataset, e.g. ``client.dataset('supersite')``."""
        entries = self._entries()
        if name not in entries:
            raise ValueError(f'unknown dataset {name!r}; available: {", ".join(entries)}')
        return CatalogDataset(self, entries[name])

    def get(self, name: str, *, start, end, **params) -> pd.DataFrame:
        """Shortcut for ``client.dataset(name).get(start=..., end=..., **params)``."""
        return self.dataset(name).get(start=start, end=end, **params)

    def _entries(self) -> dict[str, dict]:
        if self._catalog is None:
            self._catalog = {d['name']: d for d in self._json('datasets', {})}
        return self._catalog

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

    def _text(self, endpoint: str, params: dict, check, *, until: date | None = None) -> str:
        """The response body, checked by ``check(response)``. With ``until`` (the last day the request
        covers) the body is cached on disk, unless that day is too recent for the data to be final."""
        cache = self._cache if until is not None and until < _today() - timedelta(days=RECENT_DAYS) else None
        if cache is None:
            r = self._get(endpoint, params)
            check(r)
            return r.text
        key = cache.key(self.base_url, endpoint, params)
        text = cache.read(key)
        if text is None:
            r = self._get(endpoint, params)
            check(r)
            text = r.text
            cache.write(key, text)
        return text

    def _json(self, endpoint: str, params: dict, *, until: date | None = None):
        def check(r):
            try:
                r.json()
            except ValueError as e:
                raise FetchError('the response is not JSON; check that base_url points at the AeroViz site',
                                 r.status_code) from e
        return json.loads(self._text(endpoint, params, check, until=until))

    def _csv(self, endpoint: str, params: dict, *, until: date | None = None) -> pd.DataFrame:
        def check(r):
            if not r.headers.get('content-type', '').startswith('text/csv'):
                raise FetchError('the response is not CSV; check that base_url points at the AeroViz site',
                                 r.status_code)
        text = self._text(endpoint, params, check, until=until)
        # every value column is float64, also when a piece is empty or happens to hold only integers
        df = pd.read_csv(io.StringIO(text), index_col='time').astype('float64')
        df.index = pd.to_datetime(df.index, utc=True).tz_convert(TIMEZONE).rename('time')
        return df


class CatalogDataset:
    """One dataset from the server's catalog. Its lookups (``stations``, ``variables``, …) are
    methods named by the server; :meth:`describe` lists the parameters :meth:`get` takes.

    Importable as ``Dataset`` too. The class itself is not *named* ``Dataset`` because
    debuggers pick a table viewer by type name: PyCharm takes any object whose type is
    called ``Dataset`` for a Hugging Face one and calls ``.to_pandas()`` on it, which
    surfaced as an ``AttributeError`` whenever one of these sat in the variables pane.
    """

    def __init__(self, client: Client, entry: dict) -> None:
        self._client = client
        self._entry = entry
        self.name = entry['name']
        self.title = entry['title']
        self.description = entry['description']

    def __repr__(self) -> str:
        return f'Dataset({self.name!r}: {self.title})'

    def __dir__(self) -> list:
        return sorted(set(super().__dir__()) | set(self._entry['lookups']))

    def __getattr__(self, attr: str):
        lookups = self.__dict__.get('_entry', {}).get('lookups', {})
        if attr in lookups:
            return functools.partial(self.lookup, attr)
        raise AttributeError(f'Dataset {self.__dict__.get("name")!r} has no attribute or lookup {attr!r}')

    @property
    def lookups(self) -> list[str]:
        return list(self._entry['lookups'])

    def describe(self) -> pd.DataFrame:
        """The parameters :meth:`get` takes besides ``start`` and ``end`` (inclusive dates)."""
        df = pd.DataFrame(self._entry['params']).set_index('name')
        df.attrs = {'dataset': self.name, 'title': self.title, 'description': self.description,
                    'lookups': {k: v['description'] for k, v in self._entry['lookups'].items()}}
        return df

    def lookup(self, which: str, *args, **params) -> pd.DataFrame:
        """Call one of the dataset's lookups. Positional arguments follow the lookup's parameters."""
        spec = self._entry['lookups'].get(which)
        if spec is None:
            raise ValueError(f'{self.name} has no lookup {which!r}; available: {", ".join(self.lookups)}')
        if len(args) > len(spec['params']):
            raise TypeError(f'{which}() takes at most {len(spec["params"])} positional arguments: {spec["params"]}')
        given = dict(zip(spec['params'], args, strict=False)) | params
        unknown = set(given) - set(spec['params'])
        if unknown:
            raise TypeError(f'{which}() got unexpected parameters {sorted(unknown)}; it takes {spec["params"]}')
        data = self._client._json(spec['path'], {k: _param(v) for k, v in given.items() if v is not None})
        extra = {}
        if spec['rows']:
            extra = {k: v for k, v in data.items() if k != spec['rows']}
            data = data[spec['rows']]
        df = pd.DataFrame(data)
        for col in _TIME_COLUMNS:
            if col in df:
                df[col] = pd.to_datetime(df[col], utc=True).dt.tz_convert(TIMEZONE)
        if spec['index'] and len(df):
            df = df.set_index(spec['index'])
        df.attrs = extra
        return df

    def get(self, *, start, end, **params) -> pd.DataFrame:
        """Fetch the data, indexed in Taipei time. ``end`` is inclusive; long ranges are fetched in
        pieces. Units, the meaning of the timestamp and usage notes are in ``.attrs``; usage notes
        are also raised as :class:`DataNote` warnings."""
        first, last = _as_date(start, 'start'), _as_date(end, 'end')
        if last < first:
            raise ValueError('end is before start')
        spec = {p['name']: p for p in self._entry['params']}
        unknown = set(params) - set(spec)
        if unknown:
            raise TypeError(f'{self.name} got unexpected parameters {sorted(unknown)}; it takes {list(spec)}')
        missing = [n for n, p in spec.items() if p['required'] and params.get(n) is None]
        if missing:
            raise TypeError(f'{self.name} needs {missing}; see dataset({self.name!r}).describe()')
        for n, value in params.items():
            choices = spec[n]['choices']
            if choices and value is not None and str(value) not in choices:
                raise ValueError(f'{n} must be one of {choices}, got {value!r}')
        query = {n: _param(v) for n, v in params.items() if v is not None}

        limit = self._entry['max_days']
        by = limit['by']
        days = limit['values'].get(query.get(by) or (spec[by]['default'] if by else None), limit['default'])
        frames = [self._client._csv(self._entry['path'], {**query, 'format': 'csv', 'start': a.isoformat(),
                                                          'end': b.isoformat()}, until=b)
                  for a, b in _chunks(first, last, days)]
        df = _join(frames)

        meta = self._client._json(f'datasets/{self.name}/meta',
                                  {**query, 'start': first.isoformat(), 'end': last.isoformat()}, until=last)
        if meta['column_name']:
            df.columns = pd.Index([float(c) for c in df.columns], name=meta['column_name'])
        df.attrs = {'dataset': self.name, **meta['attrs'], 'time_label': meta['time_label'],
                    'units': {k: v for k, v in meta['units'].items() if k in df.columns},
                    'notes': meta['notes']}
        for text in meta['warnings']:
            warnings.warn(text, DataNote, stacklevel=2)
        return df


Dataset = CatalogDataset    # the public name; see the class docstring for why it is an alias


def _param(value) -> str:
    """Lists go as comma-separated values; everything else as text."""
    if isinstance(value, (list, tuple, set)):
        return ','.join(str(v) for v in value)
    return str(value)


def _join(frames: list) -> pd.DataFrame:
    """Join the pieces of a split range; an all-empty range keeps the header's columns."""
    filled = [f for f in frames if len(f)]
    return pd.concat(filled) if filled else frames[0]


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


def _today() -> date:
    return datetime.now(ZoneInfo(TIMEZONE)).date()


def _chunks(start: date, end: date, size: int):
    """Split an inclusive range into non-overlapping pieces of at most ``size`` days."""
    while start <= end:
        last = min(start + timedelta(days=size - 1), end)
        yield start, last
        start = last + timedelta(days=1)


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
