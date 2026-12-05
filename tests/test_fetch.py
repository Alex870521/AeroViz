"""AeroViz.fetch on its own: chunking, retries, errors, dtypes — against a fake session.

The contract with the real server is tested on the server side, against the
AeroViz release installed there.
"""
from __future__ import annotations

import gzip
import json
import os
import time
import warnings
from datetime import date, datetime, timedelta

import pandas as pd
import pytest
import requests

from AeroViz.fetch import client as client_module
from AeroViz.fetch import (
    AuthError,
    BadRequest,
    Client,
    ConnectionFailed,
    DataNote,
    FetchError,
    RateLimited,
    ServerError,
)

KEY = 'avk_test'
URL = 'http://lab.test'


class Response:
    def __init__(self, status=200, body='', kind='application/json', headers=None):
        self.status_code = status
        self.text = body if isinstance(body, str) else json.dumps(body)
        self.headers = {'content-type': kind, **(headers or {})}

    def json(self):
        return json.loads(self.text)


def csv_response(*rows, header='time,bc_880nm'):
    return Response(body='\n'.join([header, *rows]) + '\n', kind='text/csv; charset=utf-8')


def param(name, required=True, choices=None, default=None, multiple=False):
    return {'name': name, 'description': f'{name} help', 'required': required, 'choices': choices,
            'default': default, 'multiple': multiple}


CATALOG = [
    {'name': 'supersite', 'title': 'Lab hourly data', 'description': 'hourly', 'path': 'timeseries',
     'columns': 'variables',
     'params': [param('station'), param('instrument'), param('variables', required=False, multiple=True)],
     'max_days': {'default': 366, 'by': None, 'values': {}},
     'lookups': {'stations': {'path': 'stations', 'description': 's', 'params': [], 'rows': None,
                              'index': 'station_code'},
                 'variables': {'path': 'variables', 'description': 'v', 'params': ['station', 'instrument'],
                               'rows': 'variables', 'index': None}}},
    {'name': 'psd', 'title': 'Size distributions', 'description': 'psd', 'path': 'psd', 'columns': 'diameters',
     'params': [param('station'), param('instrument', choices=['SMPS', 'APS']),
                param('resolution', required=False, choices=['1hr', '6min'], default='1hr')],
     'max_days': {'default': 366, 'by': 'resolution', 'values': {'1hr': 366, '6min': 31}},
     'lookups': {}},
    {'name': 'codis', 'title': 'CWA stations', 'description': 'codis', 'path': 'codis/timeseries',
     'columns': 'variables', 'params': [param('site'), param('variables', required=False, multiple=True)],
     'max_days': {'default': 366, 'by': None, 'values': {}},
     'lookups': {'stations': {'path': 'codis/stations', 'description': 's', 'params': [], 'rows': None,
                              'index': 'site'}}},
]


def catalog():
    return Response(body=CATALOG)


def meta(notes=(), warn=(), units=None, attrs=None, column_name=None, label='hour_start'):
    return Response(body={'dataset': 'x', 'time_label': label, 'column_name': column_name,
                          'units': units if units is not None else {'bc_880nm': 'ng/m³', 'ebc': 'ng/m³'},
                          'attrs': attrs or {'station': 'FS', 'instrument': 'AE33'},
                          'notes': list(notes), 'warnings': list(warn)})


class Session:
    """Return the queued responses in order and record every call."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture(autouse=True)
def cache_dir(tmp_path, monkeypatch):
    """Every test gets its own empty cache folder, never the user's."""
    folder = tmp_path / 'cache'
    monkeypatch.setenv('AEROVIZ_CACHE_DIR', str(folder))
    return folder


def client(*responses, **kwargs):
    session = Session(*responses)
    c = Client(KEY, URL, session=session, **kwargs)
    c.waits = []
    c._sleep = c.waits.append
    return c, session


def fetch(c, **override):
    params = {'station': 'FS', 'instrument': 'AE33', 'variables': ['bc_880nm'],
              'start': '2025-10-01', 'end': '2025-10-01'} | override
    return c.get('supersite', **params)


# ── settings ────────────────────────────────────────────────────

def test_reads_environment(monkeypatch):
    monkeypatch.setenv('AEROVIZ_API_KEY', 'avk_env\n')
    monkeypatch.setenv('AEROVIZ_API_URL', 'http://lab.test/')
    session = Session(Response(body=[]))
    Client(session=session).datasets()
    url, kwargs = session.calls[0]
    assert url == 'http://lab.test/api/v2/dataset/datasets'
    assert kwargs['headers'] == {'X-API-Key': 'avk_env'}


@pytest.mark.parametrize('key, url, message', [
    ('', URL, 'no API key'),
    (KEY, '', 'no API URL'),
    (KEY, 'lab.test', 'no API URL'),
])
def test_missing_settings(monkeypatch, key, url, message):
    monkeypatch.delenv('AEROVIZ_API_KEY', raising=False)
    monkeypatch.delenv('AEROVIZ_API_URL', raising=False)
    with pytest.raises(ValueError, match=message):
        Client(key, url)


@pytest.mark.parametrize('bad', ['avk_se cret', 'avk_se\ncret', 'avk_密'])
def test_malformed_key_is_not_echoed(bad):
    with pytest.raises(ValueError) as caught:
        Client(bad, URL)
    assert 'avk_' not in str(caught.value)


def test_repr_hides_key():
    assert KEY not in repr(Client(KEY, URL))


def test_never_follows_redirects():
    c, session = client(Response(302, headers={'Location': 'http://elsewhere.test/'}))
    with pytest.raises(FetchError) as caught:
        c.datasets()
    assert caught.value.status_code == 302
    assert session.calls[0][1]['allow_redirects'] is False
    assert len(session.calls) == 1


# ── catalog ────────────────────────────────────────────────────

def test_datasets_table():
    c, _ = client(catalog())
    df = c.datasets()
    assert list(df.index) == ['supersite', 'psd', 'codis'] and df.index.name == 'name'
    assert df.loc['supersite', 'required'] == ['station', 'instrument']
    assert df.loc['supersite', 'lookups'] == ['stations', 'variables']


def test_catalog_is_read_once():
    c, session = client(catalog())
    c.dataset('psd'), c.dataset('codis'), c.datasets()
    assert len(session.calls) == 1


def test_unknown_dataset_names_the_real_ones():
    c, _ = client(catalog())
    with pytest.raises(ValueError, match="unknown dataset 'cwb'; available: supersite, psd, codis"):
        c.dataset('cwb')


def test_describe_lists_parameters():
    c, _ = client(catalog())
    df = c.dataset('psd').describe()
    assert list(df.index) == ['station', 'instrument', 'resolution']
    assert df.loc['resolution', 'default'] == '1hr' and not df.loc['resolution', 'required']
    assert df.attrs['title'] == 'Size distributions'


def test_lookups_are_methods_named_by_the_server():
    c, session = client(catalog(), Response(body=[
        {'station_code': 'FS', 'instruments': ['AE33'], 'first_time': '2025-01-01T00:00:00+08:00'}]))
    ds = c.dataset('supersite')
    assert {'stations', 'variables'} <= set(dir(ds)) and ds.lookups == ['stations', 'variables']
    df = ds.stations()
    assert df.loc['FS', 'instruments'] == ['AE33'] and str(df['first_time'].dt.tz) == 'Asia/Taipei'
    assert session.calls[1][0].endswith('/api/v2/dataset/stations')


def test_lookup_with_parameters_rows_and_attrs():
    c, session = client(catalog(), Response(body={'time_label': 'hour_start', 'notes': [{'text': 'x'}],
                                                  'variables': [{'name': 'bc_880nm', 'unit': 'ng/m³'}]}))
    df = c.dataset('supersite').variables('FS', instrument='AE33')
    assert session.calls[1][1]['params'] == {'station': 'FS', 'instrument': 'AE33'}
    assert list(df['name']) == ['bc_880nm'] and df.attrs == {'time_label': 'hour_start', 'notes': [{'text': 'x'}]}


def test_bad_lookups_never_reach_the_server():
    c, session = client(catalog())
    ds = c.dataset('codis')
    with pytest.raises(AttributeError, match="no attribute or lookup 'variables'"):
        ds.variables()
    with pytest.raises(TypeError, match='unexpected parameters'):
        ds.stations(site='1')
    with pytest.raises(TypeError, match='at most 0 positional'):
        ds.stations('1')
    assert len(session.calls) == 1


# ── get ────────────────────────────────────────────────────────

def test_dataframe_shape_types_and_attrs():
    c, session = client(catalog(), csv_response('2025-10-01T00:00:00+08:00,716.5', '2025-10-01T01:00:00+08:00,'),
                        meta())
    df = fetch(c)
    assert str(df.index.tz) == 'Asia/Taipei' and df.index.name == 'time'
    assert df.index[0] == pd.Timestamp('2025-10-01 00:00', tz='Asia/Taipei')
    assert df['bc_880nm'].dtype == 'float64' and df['bc_880nm'].iloc[0] == 716.5
    assert pd.isna(df['bc_880nm'].iloc[1])
    assert df.attrs == {'dataset': 'supersite', 'station': 'FS', 'instrument': 'AE33', 'time_label': 'hour_start',
                        'units': {'bc_880nm': 'ng/m³'}, 'notes': []}
    url, kwargs = session.calls[1]
    assert url.endswith('/api/v2/dataset/timeseries')
    assert kwargs['params'] == {'station': 'FS', 'instrument': 'AE33', 'variables': 'bc_880nm', 'format': 'csv',
                                'start': '2025-10-01', 'end': '2025-10-01'}
    url, kwargs = session.calls[2]
    assert url.endswith('/api/v2/dataset/datasets/supersite/meta') and 'format' not in kwargs['params']


def test_integers_and_empty_results_are_float():
    c, _ = client(catalog(), csv_response('2025-10-01T00:00:00+08:00,7'), meta())
    assert fetch(c)['bc_880nm'].dtype == 'float64'
    c, _ = client(catalog(), csv_response(), meta(), cache=False)      # the same request: not from the cache
    df = fetch(c)
    assert df.empty and list(df.columns) == ['bc_880nm'] and df['bc_880nm'].dtype == 'float64'
    assert str(df.index.tz) == 'Asia/Taipei'


@pytest.mark.parametrize('days, expected', [(1, 1), (366, 1), (367, 2), (1000, 3)])
def test_long_ranges_are_split_without_gaps(days, expected):
    start = date(2023, 1, 1)
    end = start + timedelta(days=days - 1)
    c, session = client(catalog(), *[csv_response() for _ in range(expected)], meta())
    fetch(c, start=start, end=end)
    sent = [(date.fromisoformat(k['params']['start']), date.fromisoformat(k['params']['end']))
            for _, k in session.calls[1:-1]]
    assert len(sent) == expected and sent[0][0] == start and sent[-1][1] == end
    assert all((b - a).days + 1 <= 366 for a, b in sent)
    assert all(nxt[0] == prev[1] + timedelta(days=1) for prev, nxt in zip(sent, sent[1:]))
    assert session.calls[-1][1]['params']['start'] == start.isoformat()
    assert session.calls[-1][1]['params']['end'] == end.isoformat()


@pytest.mark.parametrize('resolution, pieces', [(None, 1), ('1hr', 1), ('6min', 2)])
def test_piece_size_can_depend_on_a_parameter(resolution, pieces):
    c, session = client(catalog(), *[psd_csv() for _ in range(pieces)], psd_meta())
    c.get('psd', station='FS', instrument='SMPS', resolution=resolution, start='2025-10-01', end='2025-11-15')
    assert len(session.calls) == 1 + pieces + 1


def test_chunks_are_joined_even_when_one_is_empty():
    c, _ = client(catalog(), csv_response('2023-01-01T00:00:00+08:00,1'), csv_response(),
                  csv_response('2025-01-05T00:00:00+08:00,'), meta())
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        df = fetch(c, start='2023-01-01', end='2025-01-05')
    assert len(df) == 2 and df.index.is_monotonic_increasing and df['bc_880nm'].dtype == 'float64'


@pytest.mark.parametrize('variables, expected', [
    (['bc_880nm', 'ebc'], 'bc_880nm,ebc'),
    (('bc_880nm',), 'bc_880nm'),
    ('bc_880nm', 'bc_880nm'),
    (None, None),
])
def test_list_parameters_are_comma_joined(variables, expected):
    c, session = client(catalog(), csv_response(), meta())
    fetch(c, variables=variables)
    assert session.calls[1][1]['params'].get('variables') == expected


def test_numbers_are_sent_as_text():
    c, session = client(catalog(), csv_response(header='time,visibility'), meta(units={}, attrs={'site': '467441'}))
    c.get('codis', site=467441, start='2025-10-01', end='2025-10-01')
    assert session.calls[1][1]['params']['site'] == '467441'
    assert session.calls[1][0].endswith('/api/v2/dataset/codis/timeseries')


@pytest.mark.parametrize('override, error, message', [
    ({'colour': 'red'}, TypeError, 'unexpected parameters'),
    ({'station': None}, TypeError, "needs \\['station'\\]"),
])
def test_bad_parameters_never_reach_the_server(override, error, message):
    c, session = client(catalog())
    with pytest.raises(error, match=message):
        fetch(c, **override)
    assert len(session.calls) == 1


def test_choices_are_checked_before_any_request():
    c, session = client(catalog())
    with pytest.raises(ValueError, match="resolution must be one of \\['1hr', '6min'\\]"):
        c.get('psd', station='FS', instrument='SMPS', resolution='5min', start='2025-10-01', end='2025-10-01')
    assert len(session.calls) == 1


@pytest.mark.parametrize('value', ['2025-10-01', date(2025, 10, 1), datetime(2025, 10, 1), pd.Timestamp('2025-10-01')])
def test_accepted_dates(value):
    c, session = client(catalog(), csv_response(), meta())
    fetch(c, start=value)
    assert session.calls[1][1]['params']['start'] == '2025-10-01'


@pytest.mark.parametrize('override, error', [
    ({'start': '2025/10/01'}, ValueError),
    ({'start': datetime(2025, 10, 1, 12)}, ValueError),
    ({'start': 20251001}, TypeError),
    ({'end': '2025-09-30'}, ValueError),
])
def test_bad_dates_never_reach_the_server(override, error):
    c, session = client(catalog())
    with pytest.raises(error):
        fetch(c, **override)
    assert len(session.calls) <= 1


# ── usage notes ────────────────────────────────────────────────

def test_server_warnings_are_raised_and_notes_kept():
    note = {'text': '這段偏低', 'since': '2025-10'}
    c, _ = client(catalog(), csv_response(), meta(notes=[note], warn=['FS AE33: 這段偏低']))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        df = fetch(c)
    assert [(w.category, str(w.message)) for w in caught] == [(DataNote, 'FS AE33: 這段偏低')]
    assert df.attrs['notes'] == [note]


# ── size distributions (columns are diameters) ───────────────

def psd_csv(*rows):
    return csv_response(*rows, header='time,11.8,12.2')


def psd_meta():
    return meta(units={}, column_name='diameter_nm',
                attrs={'station': 'FS', 'instrument': 'SMPS', 'resolution': '1hr', 'size_unit': 'nm',
                       'unit': 'dN/dlogDp (#/cm³)'})


def test_diameter_columns_are_numbers():
    c, _ = client(catalog(), psd_csv('2025-10-01T00:00:00+08:00,100,'), psd_meta())
    df = c.get('psd', station='FS', instrument='SMPS', start='2025-10-01', end='2025-10-01')
    assert list(df.columns) == [11.8, 12.2] and df.columns.name == 'diameter_nm'
    assert df.iloc[0][11.8] == 100.0 and df.attrs['size_unit'] == 'nm' and df.attrs['units'] == {}


# ── errors and retries ──────────────────────────────────────────────

@pytest.mark.parametrize('status, error', [
    (400, BadRequest), (401, AuthError), (403, AuthError), (404, FetchError), (500, ServerError), (502, ServerError),
])
def test_status_codes(status, error):
    c, _ = client(Response(status, {'detail': '伺服器的說明'}))
    with pytest.raises(error, match='伺服器的說明') as caught:
        c.datasets()
    assert caught.value.status_code == status


def test_validation_error_is_readable():
    body = {'detail': [{'loc': ['query', 'station'], 'msg': 'Field required'}]}
    c, _ = client(Response(422, body))
    with pytest.raises(BadRequest, match='station: Field required'):
        c.datasets()


def test_non_json_error_body():
    c, _ = client(Response(502, '<html>Bad gateway</html>', 'text/html'))
    with pytest.raises(ServerError, match='Bad gateway'):
        c.datasets()


@pytest.mark.parametrize('call', [lambda c: c.datasets(), fetch])
def test_web_page_instead_of_api(call):
    html = Response(200, '<html></html>', 'text/html')
    c, _ = client(*([html] if call is not fetch else [catalog(), html]))
    with pytest.raises(FetchError, match='base_url'):
        call(c)


def test_retries_after_rate_limit():
    limited = Response(429, {'detail': '超過'}, headers={'Retry-After': '7'})
    c, session = client(limited, Response(body=[]))
    c.datasets()
    assert c.waits == [7]
    assert len(session.calls) == 2


def test_gives_up_after_retries():
    c, session = client(*[Response(429, {'detail': '超過'}) for _ in range(4)])
    with pytest.raises(RateLimited):
        c.datasets()
    assert c.waits == [60, 60, 60]
    assert len(session.calls) == 4


@pytest.mark.parametrize('header, expected', [('abc', 60), ('0', 1), ('120', 120)])
def test_retry_wait_is_bounded(header, expected):
    c, _ = client(Response(429, headers={'Retry-After': header}), Response(body=[]))
    c.datasets()
    assert c.waits == [expected]


def test_a_long_wait_is_reported_instead_of_retried():
    limited = Response(429, {'detail': '超過每日下載上限'}, headers={'Retry-After': '36000'})
    c, session = client(limited)
    with pytest.raises(RateLimited, match='每日下載上限'):
        c.datasets()
    assert c.waits == []
    assert len(session.calls) == 1


@pytest.mark.parametrize('failure', [requests.ConnectionError('refused'), requests.Timeout('slow')])
def test_network_failures(failure):
    c, _ = client(failure)
    with pytest.raises(ConnectionFailed, match='lab.test'):
        c.datasets()


def test_dataset_type_is_not_named_like_a_table():
    """PyCharm's debugger treats any type *named* ``Dataset`` as a Hugging Face dataset and
    calls ``.to_pandas()`` on it. Keep the public import, not the type name."""
    from AeroViz.fetch import Dataset
    from AeroViz.fetch.client import CatalogDataset
    assert Dataset is CatalogDataset
    assert CatalogDataset.__name__ not in {'Dataset', 'DataFrame', 'Series', 'Table'}


# ── cache ──────────────────────────────────────────────────────

def test_a_rerun_is_served_from_the_cache(cache_dir):
    c, session = client(catalog(), csv_response('2025-10-01T00:00:00+08:00,716.5'), meta(notes=['a note']))
    first = fetch(c)
    again, session2 = client(catalog())         # a new script run: only the catalog is fetched
    second = fetch(again)
    assert len(session.calls) == 3 and len(session2.calls) == 1
    pd.testing.assert_frame_equal(first, second)
    assert second.attrs == first.attrs
    assert len(list(cache_dir.glob('*.gz'))) == 2     # one piece + its meta


def test_the_cache_folder_is_private(cache_dir):
    c, _ = client(catalog(), csv_response(), meta())
    fetch(c)
    assert cache_dir.stat().st_mode & 0o077 == 0


def test_different_parameters_are_different_entries():
    c, session = client(catalog(), csv_response(), meta(), csv_response(), meta())
    fetch(c)
    fetch(c, variables=['ebc'])
    assert len(session.calls) == 5


def test_recent_data_is_always_fetched(monkeypatch):
    monkeypatch.setattr(client_module, '_today', lambda: date(2025, 10, 5))
    c, session = client(catalog(), csv_response(), meta(), csv_response(), meta())
    fetch(c)
    fetch(c)
    assert len(session.calls) == 5


def test_only_the_recent_piece_of_a_long_range_is_fetched_again(monkeypatch):
    monkeypatch.setattr(client_module, '_today', lambda: date(2025, 1, 10))
    c, session = client(catalog(), csv_response(), csv_response(), meta(),
                        csv_response(), meta())
    fetch(c, start='2023-12-01', end='2025-01-08')      # two pieces; the second ends 2 days ago
    fetch(c, start='2023-12-01', end='2025-01-08')
    again = [k['params']['end'] for _, k in session.calls[4:]]
    assert again == ['2025-01-08', '2025-01-08']        # the recent piece and the meta, not the old piece


def test_an_entry_expires_after_a_week(cache_dir):
    c, session = client(catalog(), csv_response(), meta(), csv_response(), meta())
    fetch(c)
    old = time.time() - 6 * 24 * 3600     # still fresh after six days
    for path in cache_dir.glob('*.gz'):
        os.utime(path, (old, old))
    fetch(c)
    assert len(session.calls) == 3
    old = time.time() - 8 * 24 * 3600
    for path in cache_dir.glob('*.gz'):
        os.utime(path, (old, old))
    fetch(c)
    assert len(session.calls) == 5


def test_a_corrupt_entry_is_fetched_again(cache_dir):
    c, session = client(catalog(), csv_response(), meta(), csv_response('2025-10-01T00:00:00+08:00,1'), meta())
    fetch(c)
    for path in cache_dir.glob('*.gz'):
        path.write_bytes(b'not gzip')
    assert fetch(c)['bc_880nm'].iloc[0] == 1
    assert len(session.calls) == 5


def test_errors_are_not_cached(cache_dir):
    c, session = client(catalog(), Response(500, {'detail': 'boom'}), csv_response(), meta())
    with pytest.raises(ServerError):
        fetch(c)
    fetch(c)
    assert len(session.calls) == 4


def test_cache_can_be_turned_off(cache_dir):
    c, session = client(catalog(), csv_response(), meta(), csv_response(), meta(), cache=False)
    fetch(c)
    fetch(c)
    assert len(session.calls) == 5 and not cache_dir.exists()
    assert c.clear_cache() == 0


def test_cache_folder_can_be_given(tmp_path, cache_dir):
    folder = tmp_path / 'mine'
    c, _ = client(catalog(), csv_response(), meta(), cache=folder)
    fetch(c)
    assert len(list(folder.glob('*.gz'))) == 2 and not cache_dir.exists()


def test_clear_cache(cache_dir):
    c, session = client(catalog(), csv_response(), meta(), csv_response(), meta())
    fetch(c)
    assert c.clear_cache() == 2
    fetch(c)
    assert len(session.calls) == 5


def test_catalog_and_lookups_are_never_cached(cache_dir):
    c, session = client(catalog(), Response(body=[{'station_code': 'FS'}]))
    c.dataset('supersite').stations()
    assert not cache_dir.exists()


def test_the_key_is_not_in_the_cache(cache_dir):
    c, _ = client(catalog(), csv_response(), meta())
    fetch(c)
    for path in cache_dir.iterdir():
        assert KEY not in path.name
        assert KEY.encode() not in gzip.decompress(path.read_bytes())
