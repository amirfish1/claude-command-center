#!/usr/bin/env python3
"""Boot sidebar list first byte stays near the handler, on deployed telemetry.

CCC-893: token-holding boots that stayed on the page connection saw the
browser's first byte about 4.5s after the handler returned. The boot read
now asks the reader first. Score boot list_read ttfb on builds that contain
the fix. Missing samples stay pending.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import perf_gate

BUDGET_MS = 1500
MINIMUM = 5


def check(events, repo, commit):
    deployed = perf_gate._Deployed(repo, commit)
    values = []
    rows = perf_gate._read_rows(events, datetime.now(timezone.utc) - timedelta(hours=24),
                                'list_read')
    for row in rows:
        if row.get('kind') != 'list_read' or not deployed(row):
            continue
        detail = row.get('detail') if isinstance(row.get('detail'), dict) else {}
        boot = detail.get('boot')
        if not isinstance(boot, dict):
            continue
        ttfb = detail.get('ttfb_ms')
        if not isinstance(ttfb, (int, float)):
            continue
        values.append(float(ttfb))
    p95 = perf_gate._percentile(values, 95) if values else None
    status = 'pending' if len(values) < MINIMUM else 'pass' if p95 <= BUDGET_MS else 'fail'
    return {
        'status': status,
        'real_data': bool(values),
        'evidence': {
            'commit': commit,
            'events': str(events),
            'window_hours': 24,
            'budget_ms': BUDGET_MS,
            'samples': len(values),
            'minimum': MINIMUM,
            'p95_ttfb_ms': p95,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--repo', default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--events', default=str(perf_gate.DEFAULT_EVENTS))
    args = parser.parse_args()
    print(json.dumps(check(args.events, args.repo, args.commit)))


if __name__ == '__main__':
    main()
