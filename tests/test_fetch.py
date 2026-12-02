"""AeroViz.fetch on its own: chunking, retries, errors, dtypes — against a fake session.

The contract with the real server is tested on the server side, against the
AeroViz release installed there.
"""
from __future__ import annotations

import json
import warnings
from datetime import date, datetime, timedelta

import pandas as pd
import pytest
import requests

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


def meta(notes=()):
    return Response(body={'station': 'FS', 'time_label': 'hour_start', 'notes': list(notes),
                          'variables': [{'name': 'bc_880nm', 'unit': 'ng/m³'}, {'name': 'ebc', 'unit': 'ng/m³'}]})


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


def client(*responses):
    session = Session(*responses)
    c = Client(KEY, URL, session=session)
    c.waits = []
    c._sleep = c.waits.append
    return c, session


def fetch(c, **override):
    params = {'start': '2025-10-01', 'end': '2025-10-01'} | override
    return c.timeseries('FS', 'AE33', ['bc_880nm'], **params)


# ── settings ────────────────────────────────────────────────────

def test_reads_environment(monkeypatch):
    monkeypatch.setenv('AEROVIZ_API_KEY', 'avk_env\n')
    monkeypatch.setenv('AEROVIZ_API_URL', 'http://lab.test/')
    session = Session(Response(body=[]))
    Client(session=session).stations()
    url, kwargs = session.calls[0]
    assert url == 'http://lab.test/api/v2/dataset/stations'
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
        c.stations()
    assert caught.value.status_code == 302
    assert session.calls[0][1]['allow_redirects'] is False
    assert len(session.calls) == 1


# ── timeseries ────────────────────────────────────────────────

def test_dataframe_shape_and_types():
    c, _ = client(csv_response('2025-10-01T00:00:00+08:00,716.5', '2025-10-01T01:00:00+08:00,'), meta())
    df = fetch(c)
    assert str(df.index.tz) == 'Asia/Taipei'
    assert df.index.name == 'time'
    assert df.index[0] == pd.Timestamp('2025-10-01 00:00', tz='Asia/Taipei')
    assert df['bc_880nm'].dtype == 'float64'
    assert df['bc_880nm'].iloc[0] == 716.5
    assert pd.isna(df['bc_880nm'].iloc[1])


def test_naive_taipei_time_when_not_tz_aware():
    c, _ = client(csv_response('2025-10-01T00:00:00+08:00,716.5', '2025-10-01T01:00:00+08:00,'), meta())
    df = fetch(c, tz_aware=False)
    assert df.index.tz is None
    assert df.index.name == 'time'
    assert df.index[0] == pd.Timestamp('2025-10-01 00:00')
    assert df.attrs['timezone'] == 'Asia/Taipei'
    assert df.attrs['units'] == {'bc_880nm': 'ng/m³'}
    assert df.attrs['time_label'] == 'hour_start'


def test_empty_result_keeps_columns_and_types():
    c, _ = client(csv_response(), meta())
    df = fetch(c)
    assert df.empty
    assert list(df.columns) == ['bc_880nm']
    assert df['bc_880nm'].dtype == 'float64'
    assert str(df.index.tz) == 'Asia/Taipei'


@pytest.mark.parametrize('days, expected', [(1, 1), (366, 1), (367, 2), (1000, 3)])
def test_long_ranges_are_split_without_gaps(days, expected):
    start = date(2023, 1, 1)
    end = start + timedelta(days=days - 1)
    c, session = client(*[csv_response() for _ in range(expected)], meta())
    fetch(c, start=start, end=end)
    sent = [(date.fromisoformat(k['params']['start']), date.fromisoformat(k['params']['end']))
            for _, k in session.calls[:-1]]
    assert len(sent) == expected
    assert sent[0][0] == start
    assert sent[-1][1] == end
    assert all((b - a).days + 1 <= 366 for a, b in sent)
    assert all(nxt[0] == prev[1] + timedelta(days=1) for prev, nxt in zip(sent, sent[1:]))


def test_chunks_are_joined_even_when_one_is_empty():
    c, _ = client(csv_response('2023-01-01T00:00:00+08:00,1'), csv_response(),
                  csv_response('2025-01-05T00:00:00+08:00,'), meta())
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        df = fetch(c, start='2023-01-01', end='2025-01-05')
    assert len(df) == 2
    assert df.index.is_monotonic_increasing
    assert df['bc_880nm'].dtype == 'float64'


@pytest.mark.parametrize('variables, expected', [
    (['bc_880nm', 'ebc'], 'bc_880nm,ebc'),
    (('bc_880nm',), 'bc_880nm'),
    ('bc_880nm', 'bc_880nm'),
    (None, None),
])
def test_variables_parameter(variables, expected):
    c, session = client(csv_response(), meta())
    c.timeseries('FS', 'AE33', variables, start='2025-10-01', end='2025-10-01')
    assert session.calls[0][1]['params'].get('variables') == expected


@pytest.mark.parametrize('value', ['2025-10-01', date(2025, 10, 1), datetime(2025, 10, 1), pd.Timestamp('2025-10-01')])
def test_accepted_dates(value):
    c, session = client(csv_response(), meta())
    fetch(c, start=value)
    assert session.calls[0][1]['params']['start'] == '2025-10-01'


@pytest.mark.parametrize('override, error', [
    ({'start': '2025/10/01'}, ValueError),
    ({'start': datetime(2025, 10, 1, 12)}, ValueError),
    ({'start': 20251001}, TypeError),
    ({'end': '2025-09-30'}, ValueError),
])
def test_bad_dates_never_reach_the_server(override, error):
    c, session = client()
    with pytest.raises(error):
        fetch(c, **override)
    assert session.calls == []


# ── usage notes ────────────────────────────────────────────────

@pytest.mark.parametrize('note, applies', [
    ({}, True),
    ({'variables': []}, True),
    ({'variables': ['bc_880nm']}, True),
    ({'variables': ['ebc']}, False),
    ({'since': '2025-10'}, True),
    ({'since': '2025-11'}, False),
    ({'since': '2024-01-01'}, True),
    ({'until': '2025-09-30'}, False),
    ({'since': '2025-10-01', 'until': '2025-10-01'}, True),
    ({'until': '2025-10'}, True),
])
def test_only_relevant_notes_warn(note, applies):
    c, _ = client(csv_response(), meta([{'text': '附註內容', **note}]))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        df = fetch(c)
    assert [w.category for w in caught] == ([DataNote] if applies else [])
    assert len(df.attrs['notes']) == int(applies)


# ── other queries ────────────────────────────────────────────────

def test_stations_indexed_by_code():
    c, _ = client(Response(body=[{'station_code': 'FS', 'instruments': ['AE33']}]))
    assert c.stations().loc['FS', 'instruments'] == ['AE33']


def test_variables_types_and_notes():
    row = {'instrument': 'AE33', 'name': 'bc_880nm', 'unit': 'ng/m³', 'wavelength_nm': 880,
           'first_time': '2025-10-01T00:00:00+08:00', 'last_time': '2025-10-31T23:00:00+08:00'}
    other = row | {'name': 'aae', 'wavelength_nm': None, 'first_time': None, 'last_time': None}
    c, session = client(Response(body={'time_label': 'hour_start', 'variables': [row, other], 'notes': [{'text': 'x'}]}))
    df = c.variables('FS')
    assert 'instrument' not in session.calls[0][1]['params']
    assert df['wavelength_nm'].dtype == 'Int64'
    assert str(df['first_time'].dt.tz) == 'Asia/Taipei'
    assert pd.isna(df['first_time'].iloc[1])
    assert df.attrs['notes'] == [{'text': 'x'}]


# ── errors and retries ──────────────────────────────────────────────

@pytest.mark.parametrize('status, error', [
    (400, BadRequest), (401, AuthError), (403, AuthError), (404, FetchError), (500, ServerError), (502, ServerError),
])
def test_status_codes(status, error):
    c, _ = client(Response(status, {'detail': '伺服器的說明'}))
    with pytest.raises(error, match='伺服器的說明') as caught:
        c.stations()
    assert caught.value.status_code == status


def test_validation_error_is_readable():
    body = {'detail': [{'loc': ['query', 'station'], 'msg': 'Field required'}]}
    c, _ = client(Response(422, body))
    with pytest.raises(BadRequest, match='station: Field required'):
        c.stations()


def test_non_json_error_body():
    c, _ = client(Response(502, '<html>Bad gateway</html>', 'text/html'))
    with pytest.raises(ServerError, match='Bad gateway'):
        c.stations()


@pytest.mark.parametrize('call', [lambda c: c.stations(), fetch])
def test_web_page_instead_of_api(call):
    c, _ = client(Response(200, '<html></html>', 'text/html'))
    with pytest.raises(FetchError, match='base_url'):
        call(c)


def test_retries_after_rate_limit():
    limited = Response(429, {'detail': '超過'}, headers={'Retry-After': '7'})
    c, session = client(limited, Response(body=[]))
    c.stations()
    assert c.waits == [7]
    assert len(session.calls) == 2


def test_gives_up_after_retries():
    c, session = client(*[Response(429, {'detail': '超過'}) for _ in range(4)])
    with pytest.raises(RateLimited):
        c.stations()
    assert c.waits == [60, 60, 60]
    assert len(session.calls) == 4


@pytest.mark.parametrize('header, expected', [('abc', 60), ('0', 1), ('120', 120)])
def test_retry_wait_is_bounded(header, expected):
    c, _ = client(Response(429, headers={'Retry-After': header}), Response(body=[]))
    c.stations()
    assert c.waits == [expected]


def test_a_long_wait_is_reported_instead_of_retried():
    limited = Response(429, {'detail': '超過每日下載上限'}, headers={'Retry-After': '36000'})
    c, session = client(limited)
    with pytest.raises(RateLimited, match='每日下載上限'):
        c.stations()
    assert c.waits == []
    assert len(session.calls) == 1


@pytest.mark.parametrize('failure', [requests.ConnectionError('refused'), requests.Timeout('slow')])
def test_network_failures(failure):
    c, _ = client(failure)
    with pytest.raises(ConnectionFailed, match='lab.test'):
        c.stations()
