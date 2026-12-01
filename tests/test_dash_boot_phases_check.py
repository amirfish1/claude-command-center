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
