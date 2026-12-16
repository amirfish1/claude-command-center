#!/usr/bin/env python3
"""Flag dashboard boots whose document first byte waited on something after the origin.

CCC-826: iOS boot yiasb3 took 14.0 s, with the document's first byte at 5.6 s,
while the paired list handler finished in 211 ms. Desktop boot kesplo later
carried Server-Timing: the origin spent 42 ms and the browser's request was
sent at 7 ms, but the first byte arrived at 2,695 ms. That gap is
responseStart - requestStart - the app Server-Timing duration. It is not
handler time and not a slow HTML body (those stay on the phase check).

Prints one JSON object: status pass, fail, or pending; real_data; evidence.
A window with no instrumented steady boot stays pending. One steady boot
whose gap is at least 2 s and whose startup is at least 3 s fails.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import perf_gate

GAP_MS = 2000
BOOT_MS = 3000
# A slow origin is a different failure. This check only owns the wait that
# remains after a fast handler (kesplo's app duration was 42 ms).
ORIGIN_FAST_MS = 500
WINDOW_HOURS = 24


def _gap(detail):
    ttfb = detail.get('ttfb_ms')
    request = detail.get('html_request_ms')
    server = detail.get('html_server_ms')
    if not all(isinstance(value, (int, float)) for value in (ttfb, request, server)):
        return None
    return float(ttfb) - float(request) - float(server)


def _brief(row, gap):
    detail = row.get('detail') if isinstance(row.get('detail'), dict) else {}
    return {
        'ts': row.get('ts'),
        'boot_id': row.get('boot_id'),
        'ms': row.get('ms'),
        'client': detail.get('client'),
        'ttfb_ms': detail.get('ttfb_ms'),
        'html_request_ms': detail.get('html_request_ms'),
        'html_server_ms': detail.get('html_server_ms'),
        'gap_ms': None if gap is None else round(gap),
        'cache': detail.get('html_server_cache'),
    }


def check(events, now=None):
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(hours=WINDOW_HOURS)
    rows = perf_gate._read_rows_for_kinds(events, since, ('dash_boot',))
    steady = []
    for row in rows:
        if perf_gate._steady_reason(row):
            continue
        detail = row.get('detail') if isinstance(row.get('detail'), dict) else {}
        if 'ttfb_ms' not in detail and 'scripts_fetched' not in detail:
            continue
        steady.append(row)

    stalls = []
    unclassified = []
    instrumented = 0
    for row in steady:
        detail = row.get('detail') if isinstance(row.get('detail'), dict) else {}
        gap = _gap(detail)
        ms = float(row.get('ms') or 0)
        if gap is None:
            ttfb = detail.get('ttfb_ms')
            if ms >= BOOT_MS and isinstance(ttfb, (int, float)) and ttfb >= GAP_MS:
                unclassified.append(_brief(row, None))
            continue
        instrumented += 1
        server = float(detail.get('html_server_ms'))
        if gap >= GAP_MS and ms >= BOOT_MS and server <= ORIGIN_FAST_MS:
            stalls.append(_brief(row, gap))

    reasons = []
    if stalls:
        worst = max(stalls, key=lambda item: item['gap_ms'])
        reasons.append(
            f"{len(stalls)} steady boot(s) waited >= {GAP_MS} ms after a fast origin; "
            f"worst {worst.get('boot_id') or '?'} gap {worst['gap_ms']} ms, boot {worst['ms']} ms"
        )
    if unclassified:
        reasons.append(
            f"{len(unclassified)} steady boot(s) took >= {BOOT_MS} ms with first byte "
            f">= {GAP_MS} ms and no origin split (request start and app Server-Timing)"
        )
    if reasons:
        status = 'fail'
    elif instrumented < 1:
        status = 'pending'
    else:
        status = 'pass'
    return {
        'status': status,
        'real_data': instrumented > 0 or bool(reasons),
        'evidence': {
            'window_hours': WINDOW_HOURS,
            'gap_ms': GAP_MS,
            'boot_ms': BOOT_MS,
            'origin_fast_ms': ORIGIN_FAST_MS,
            'steady': len(steady),
            'instrumented': instrumented,
            'reasons': reasons,
            'stalls': stalls[:5],
            'unclassified': unclassified[:5],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--events', default=str(perf_gate.DEFAULT_EVENTS))
    args = parser.parse_args()
    print(json.dumps(check(args.events)))


if __name__ == '__main__':
    main()
