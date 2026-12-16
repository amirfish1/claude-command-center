"""CCC-826: a fast origin plus a multi-second first byte is its own boot failure."""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys

import pytest

scripts = Path(__file__).resolve().parents[1] / 'scripts'
spec = importlib.util.spec_from_file_location('origin_gap', scripts / 'check-dash-boot-origin-gap.py')
check = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(scripts))
try:
    spec.loader.exec_module(check)
finally:
    sys.path.remove(str(scripts))

NOW = datetime(2026, 12, 16, 1, 30, tzinfo=timezone.utc)


def _write(tmp_path, rows):
    path = tmp_path / 'events.jsonl'
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    return path


def _boot(boot_id, ms, **detail):
    detail.setdefault('scripts_fetched', 1)
    detail.setdefault('client', 'ios-app')
    return {
        'ts': (NOW - timedelta(hours=1)).isoformat().replace('+00:00', 'Z'),
        'kind': 'dash_boot',
        'ms': ms,
        'boot_id': boot_id,
        'warmup': False,
        'load1': 1,
        'ncpu': 16,
        'up_s': 5000,
        'detail': detail,
    }


def test_kesplo_shape_fails(tmp_path):
    path = _write(tmp_path, [_boot(
        'kesplo', 5481, client='desktop', ttfb_ms=2695, html_request_ms=7, html_server_ms=42,
    )])
    result = check.check(path, now=NOW)
    assert result['status'] == 'fail'
    assert result['real_data']
    assert result['evidence']['stalls'][0]['gap_ms'] == 2646


def test_healthy_instrumented_boot_passes(tmp_path):
    path = _write(tmp_path, [_boot(
        'ok', 1800, ttfb_ms=40, html_request_ms=8, html_server_ms=20,
    )])
    result = check.check(path, now=NOW)
    assert result['status'] == 'pass'
    assert result['evidence']['instrumented'] == 1
    assert result['evidence']['stalls'] == []


def test_slow_body_with_a_fast_first_byte_is_not_this_gap(tmp_path):
    # o17tc2: the bytes were slow after a 138 ms first byte. The phase check owns that.
    path = _write(tmp_path, [_boot(
        'o17tc2', 4689, client='desktop', ttfb_ms=138, html_request_ms=4, html_server_ms=4,
    )])
    assert check.check(path, now=NOW)['status'] == 'pass'


def test_request_setup_is_not_a_post_origin_gap(tmp_path):
    # siv3s0 spent 884 ms before the request was sent and 118 ms after the origin.
    path = _write(tmp_path, [_boot(
        'siv3s0', 2153, ttfb_ms=1042, html_request_ms=884, html_server_ms=40,
    )])
    assert check.check(path, now=NOW)['status'] == 'pass'


def test_uninstrumented_slow_first_byte_fails(tmp_path):
    path = _write(tmp_path, [_boot('yiasb3', 14045, ttfb_ms=5626)])
    result = check.check(path, now=NOW)
    assert result['status'] == 'fail'
    assert result['evidence']['unclassified'][0]['boot_id'] == 'yiasb3'


def test_no_instrumented_boot_stays_pending(tmp_path):
    path = _write(tmp_path, [_boot('warm', 400, ttfb_ms=30)])
    result = check.check(path, now=NOW)
    assert result['status'] == 'pending'
    assert result['real_data'] is False


def test_near_restart_and_warmup_do_not_count(tmp_path):
    early = _boot('early', 9000, ttfb_ms=6000, html_request_ms=5, html_server_ms=20)
    early['up_s'] = 30
    warm = _boot('warm', 9000, ttfb_ms=6000, html_request_ms=5, html_server_ms=20)
    warm['warmup'] = True
    kept = _boot('ok', 500, ttfb_ms=20, html_request_ms=5, html_server_ms=10)
    result = check.check(_write(tmp_path, [early, warm, kept]), now=NOW)
    assert result['status'] == 'pass'
    assert result['evidence']['steady'] == 1


@pytest.mark.parametrize('server_ms', [501, 4000])
def test_slow_origin_is_not_this_watch(tmp_path, server_ms):
    path = _write(tmp_path, [_boot(
        'origin', 5481, ttfb_ms=5200, html_request_ms=7, html_server_ms=server_ms,
    )])
    assert check.check(path, now=NOW)['status'] == 'pass'
