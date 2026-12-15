"""Keep startup alerts sensitive to delays and a deployed fetch handler."""
from datetime import datetime, timezone
import importlib.util
import io
import json
from email.message import Message
from pathlib import Path
import sys

import pytest

scripts = Path(__file__).resolve().parents[1] / 'scripts'
spec = importlib.util.spec_from_file_location('dash_boot_check', scripts / 'check-dash-boot-phases.py')
check = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(scripts))
try:
    spec.loader.exec_module(check)
finally:
    sys.path.remove(str(scripts))

DASHBOARDS = {'dashboard': 'https://dashboard.example/'}


@pytest.mark.parametrize('count,ms,sw_ms,network_count,expected,reasons', [
    (8, 1428, 1, 0, 'pending', 0),
    (10, 1428, 49, 0, 'pass', 0),
    (8, 1428, 50, 0, 'fail', 1),
    (10, 3001, 1, 0, 'fail', 2),
    (10, 1428, 1, 3, 'fail', 1),
])
def test_boot_regressions(monkeypatch, tmp_path, count, ms, sw_ms, network_count, expected, reasons):
    monkeypatch.setattr(check, '_probe_document', lambda url: {'status': 'pass'})
    monkeypatch.setattr(check, '_probe_worker', lambda url: {'status': 'pass'})
    rows = [
        {
            'ts': datetime.now(timezone.utc).isoformat(),
            'kind': 'dash_boot',
            'ms': ms,
            'detail': {'scripts_fetched': 0, 'conn_ms': 1500 if index < network_count else 0},
        }
        for index in range(count)
    ]
    for row in rows[:3]:
        row['detail']['sw_ms'] = sw_ms
    events = tmp_path / 'events.jsonl'
    events.write_text(''.join(json.dumps(row) + '\n' for row in rows))

    result = check.check(events, tmp_path, '', DASHBOARDS)

    assert result['status'] == expected
    assert result['real_data']
    assert len(result['evidence']['reasons']) == reasons
    assert result['evidence']['all']['n'] == count - network_count
    assert result['evidence']['sw_navigation_boots'] == 3
    assert result['evidence']['service_worker']['max_ms'] == sw_ms
    assert result['evidence']['service_worker']['delayed_boots'] == (3 if sw_ms >= 50 else 0)


@pytest.mark.parametrize('script,expected', [
    ("// self.addEventListener('fetch', noop)\nself.addEventListener('notificationclick', focus);", 'pass'),
    ('self.addEventListener ("fetch", () => {});', 'fail'),
    ('self.onfetch = () => {};', 'fail'),
])
def test_probe_worker(monkeypatch, script, expected):
    def response(url, timeout):
        assert url == 'https://dashboard.example/sw.js'
        body = io.BytesIO(script.encode())
        body.headers = Message()
        body.headers['Content-Type'] = 'application/javascript'
        return body

    monkeypatch.setattr(check, 'urlopen', response)
    assert check._probe_worker(DASHBOARDS['dashboard'])['status'] == expected


def test_recent_search_and_full_workspace_have_separate_timings(monkeypatch, tmp_path):
    monkeypatch.setattr(check, '_probe_document', lambda url: {'status': 'pass'})
    monkeypatch.setattr(check, '_probe_worker', lambda url: {'status': 'pass'})
    rows = [{
        'ts': datetime.now(timezone.utc).isoformat(),
        'kind': 'dash_boot',
        'ms': 3500,
        'detail': {'scripts_fetched': 10, 'recent_sessions_ms': 1500,
                   'html_parser_ms': 742, 'html_server_cache': 'html-304'},
    } for _ in range(10)]
    events = tmp_path / 'events.jsonl'
    events.write_text(''.join(json.dumps(row) + '\n' for row in rows))

    report = check.check(events, tmp_path, '', DASHBOARDS)['evidence']

    assert report['all']['p95_ms'] == 3500
    assert report['recent_sessions']['p95_ms'] == 1500
    assert report['recent_sessions']['n'] == 10
    assert report['reasons'] == ['CCC-attributable boot p95 3500 ms > 3000']
    assert report['cold']['slowest'][0]['html_parser_ms'] == 742
    assert report['cold']['slowest'][0]['html_server_cache'] == 'html-304'
    assert 'html_request_ms' not in report['cold']['slowest'][0]
    assert check.check(events, tmp_path, '', DASHBOARDS, recent_only=True)['status'] == 'pass'

    for row in rows:
        row['detail']['recent_sessions_ms'] = 3200
    events.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    recent = check.check(events, tmp_path, '', DASHBOARDS, recent_only=True)
    assert recent['status'] == 'fail'
    assert recent['evidence']['reasons'] == ['recent sessions p95 3200 ms > 3000']

    events.write_text(json.dumps(rows[0]) + '\n')
    recent = check.check(events, tmp_path, '', DASHBOARDS, recent_only=True)
    assert recent['status'] == 'pending'
    assert recent['real_data'] is True


def _boot(ms, **detail):
    detail.setdefault('scripts_fetched', 0)
    return {
        'ts': datetime.now(timezone.utc).isoformat(),
        'kind': 'dash_boot',
        'ms': ms,
        'detail': detail,
    }


def test_slow_link_body_is_not_ccc_attributable(monkeypatch, tmp_path):
    # o17tc2: 703 KB of HTML and scripts at ~157 KiB/s, list call 80 ms later.
    monkeypatch.setattr(check, '_probe_document', lambda url: {'status': 'pass'})
    monkeypatch.setattr(check, '_probe_worker', lambda url: {'status': 'pass'})
    slow = _boot(4689, scripts_fetched=3, script_transfer_kb=609, scripts_end_ms=4609,
                 html_kb=94, html_ms=1333, ttfb_ms=138)
    rows = [_boot(800) for _ in range(10)] + [slow]
    events = tmp_path / 'events.jsonl'
    events.write_text(''.join(json.dumps(row) + '\n' for row in rows))

    report = check.check(events, tmp_path, '', DASHBOARDS)

    assert report['status'] == 'pass'
    assert report['evidence']['all']['n'] == 10
    assert report['evidence']['all']['p95_ms'] == 800
    assert report['evidence']['network_bound']['n'] == 1
    assert report['evidence']['network_bound']['boots'][0]['net']['transfer_kib_s'] < 330


def test_oversized_bundle_and_cache_stall_stay_attributable(monkeypatch, tmp_path):
    monkeypatch.setattr(check, '_probe_document', lambda url: {'status': 'pass'})
    monkeypatch.setattr(check, '_probe_worker', lambda url: {'status': 'pass'})
    huge = _boot(8100, scripts_fetched=2, script_transfer_kb=2000, scripts_end_ms=8000,
                 html_kb=90, html_ms=400, ttfb_ms=50)
    cached = _boot(4077, scripts_fetched=0, script_transfer_kb=8, scripts_end_ms=4015,
                   html_kb=0, html_ms=3712, ttfb_ms=0)
    rows = [_boot(500) for _ in range(9)] + [huge, cached]
    events = tmp_path / 'events.jsonl'
    events.write_text(''.join(json.dumps(row) + '\n' for row in rows))

    report = check.check(events, tmp_path, '', DASHBOARDS)['evidence']

    assert report['all']['n'] == 11
    assert report['network_bound']['n'] == 0
    assert report['all']['p95_ms'] == 8100
