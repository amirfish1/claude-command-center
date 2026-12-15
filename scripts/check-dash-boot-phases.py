#!/usr/bin/env python3
"""Check startup latency, document revalidation, and service-worker delay."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from subprocess import run
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import urlopen

import perf_gate

P95_MS, MIN_N = 3000, 10
NET_MS = 1000
NET_SHARE = 0.25
SW_DELAY_MS, SW_MIN_N = 50, 3
# CCC-793's accepted cold replay: 440 KiB/s and a 120 ms RTT. A boot whose
# document and script bodies arrive slower than this, but would finish inside
# the budget at this rate, is the link rather than the dashboard.
DESIGN_KIB_S = 440
DESIGN_SLOW_SHARE = 0.75
DESIGN_SETUP_MS = 400
MIN_TRANSFER_KB = 40
EVAL_GAP_MS = 500

# The worker handles notification clicks. A fetch handler would also route
# every dashboard request through it, including requests that just pass through.
FETCH_HANDLER = re.compile(r"""\baddEventListener\s*\(\s*(['"])fetch\1|\bonfetch\b""")


def _document(url, validator=None):
    command = ['curl', '--silent', '--show-error', '--max-time', '8',
               '--compressed', '--output', '/dev/null', '--write-out',
               '%{http_code} %{http_version} %{size_download}\n%header{etag}']
    if validator:
        command.extend(['--header', 'If-None-Match: ' + validator])
    result = run([*command, '--', url], capture_output=True, text=True, check=False)
    if result.returncode:
        return {'error': 'curl exit ' + str(result.returncode)}
    status_line, _, etag = result.stdout.partition('\n')
    code, protocol, size = status_line.split()
    if protocol == '1':  # curl's spelling for HTTP/1.0
        protocol = '1.0'
    return {'status': int(code), 'http': protocol, 'bytes': int(size), 'etag': etag}


def _document_pair(url):
    first = _document(url)
    evidence = {'initial': first}
    if 'error' in first or first['status'] in (401, 403, 429, 502, 503, 504):
        return 'pending', evidence
    if first['status'] != 200 or not first['etag'] or first['http'] == '1.0':
        return 'fail', evidence
    repeat = _document(url, first['etag'])
    evidence['repeated'] = repeat
    if 'error' in repeat or repeat['status'] in (401, 403, 429, 502, 503, 504):
        return 'pending', evidence
    if (repeat['status'] == 304 and repeat['bytes'] == 0
            and repeat['etag'] == first['etag'] and repeat['http'] != '1.0'):
        return 'pass', evidence
    return 'fail', evidence


def _probe_document(url):
    status, first = _document_pair(url)
    if status == 'pass':
        return {'status': status, 'pair': first}
    # An update between the two requests can legitimately return a new 200.
    status, second = _document_pair(url)
    return {'status': status, 'pair': second, 'prior_pair': first}


def _probe_worker(dashboard_url):
    try:
        with urlopen(urljoin(dashboard_url, '/sw.js'), timeout=8) as response:
            if response.headers.get_content_type() not in ('application/javascript', 'text/javascript'):
                return {'status': 'fail', 'reason': 'expected a JavaScript worker'}
            script = response.read(64 * 1024 + 1)
    except HTTPError as error:
        status = 'pending' if error.code in (401, 403, 429, 502, 503, 504) else 'fail'
        return {'status': status, 'reason': f'HTTP {error.code}'}
    except (URLError, OSError):
        return {'status': 'pending', 'reason': 'could not read worker'}
    if not script or len(script) > 64 * 1024:
        return {'status': 'fail', 'reason': 'unexpected worker script size'}
    code = re.sub(r'/\*.*?\*/|//[^\n]*', '', script.decode('utf-8', errors='replace'), flags=re.S)
    return {'status': 'fail', 'reason': 'found a fetch handler'} if FETCH_HANDLER.search(code) else {'status': 'pass'}


def _pct(values, pct):
    return perf_gate._percentile(values, pct) if values else None


def _net_evidence(row, first_list):
    """Measured network time of this boot, or None when nothing is measured."""
    d = row['detail']
    out = {}
    conn = d.get('conn_ms')
    if isinstance(conn, (int, float)):
        out['page_conn_ms'] = conn
    lr = first_list.get(row.get('boot_id'))
    if lr:
        ld = lr.get('detail') or {}
        rt = ld.get('rt') if isinstance(ld.get('rt'), dict) else {}
        server = ld.get('server_ms')
        wait = rt.get('req_wait_ms')
        # Resource timing of the boot's own list request: its connect, plus
        # request-sent -> first byte minus the server's handler time. Browser
        # queueing before the request is sent (rt.stall_ms minus connect) is
        # client-side boot contention, not network, and is left out.
        if isinstance(wait, (int, float)) and isinstance(server, (int, float)):
            out['list_conn_ms'] = rt.get('conn_ms') or 0
            out['list_transit_ms'] = max(0, round(wait - server))
            out['list_server_ms'] = server
            out['list_net_ms'] = out['list_conn_ms'] + out['list_transit_ms']
    return out


def _transfer_evidence(row):
    """Slow document/script body transfer that the design link would still pass.

    The list request is a poor witness: it runs after those bodies, on a warm
    connection. Time to first byte is not body throughput, so a proxy stall
    with almost no bytes (CCC-827) stays in the CCC sample. So does a bundle
    that would miss the budget even at DESIGN_KIB_S, and evaluation that
    continues after the last script byte.
    """
    detail = row.get('detail') if isinstance(row.get('detail'), dict) else {}
    boot = float(row.get('ms') or 0)
    if boot < NET_MS:
        return None
    html_kb = float(detail.get('html_kb') or 0)
    script_kb = float(detail.get('script_transfer_kb') or 0)
    total = html_kb + script_kb
    if total < MIN_TRANSFER_KB:
        return None
    fetched = detail.get('scripts_fetched') or 0
    html_ms = detail.get('html_ms')
    ttfb = detail.get('ttfb_ms')
    end = detail.get('scripts_end_ms') if fetched else html_ms
    if not isinstance(end, (int, float)) or end < boot - EVAL_GAP_MS:
        return None
    body_ms = 0.0
    if isinstance(html_ms, (int, float)) and isinstance(ttfb, (int, float)):
        body_ms += max(0, html_ms - ttfb)
    if fetched and isinstance(html_ms, (int, float)):
        body_ms += max(0, end - html_ms)
    elif fetched:
        body_ms += end
    if body_ms < NET_MS:
        return None
    design_ms = total / DESIGN_KIB_S * 1000
    if design_ms + DESIGN_SETUP_MS >= P95_MS:
        return None
    rate = total / (body_ms / 1000)
    if rate >= DESIGN_KIB_S * DESIGN_SLOW_SHARE:
        return None
    return {
        'transfer_kb': round(total),
        'transfer_body_ms': round(body_ms),
        'transfer_kib_s': round(rate),
        'transfer_design_ms': round(design_ms),
    }


def check(events, repo, commit, dashboard_urls, *, recent_only=False):
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=24)
    all_rows = perf_gate._read_rows_for_kinds(events, since, ('dash_boot', 'list_read'))
    first_list = {}
    for r in sorted((r for r in all_rows if r.get('kind') == 'list_read' and r.get('boot_id')),
                    key=lambda r: r['_ts']):
        first_list.setdefault(r['boot_id'], r)
    deployed = perf_gate._Deployed(repo, commit)
    rows = [r for r in all_rows if r.get('kind') == 'dash_boot' and deployed(r)
            and not perf_gate._steady_reason(r)]
    # Samples from before the beacon carried the split cannot be classified.
    rows = [r for r in rows if isinstance(r.get('detail'), dict) and 'scripts_fetched' in r['detail']]
    net_bound, rows_ccc = [], []
    for r in rows:
        ev = _net_evidence(r, first_list)
        transfer = _transfer_evidence(r)
        if transfer:
            ev.update(transfer)
        r['_net'] = ev
        if transfer or max(ev.get('page_conn_ms') or 0, ev.get('list_net_ms') or 0) >= NET_MS:
            net_bound.append(r)
        else:
            rows_ccc.append(r)
    warm = [r for r in rows_ccc if not r['detail'].get('scripts_fetched')]
    cold = [r for r in rows_ccc if r['detail'].get('scripts_fetched')]
    warm_ms = [float(r.get('ms') or 0) for r in warm]
    cold_ms = [float(r.get('ms') or 0) for r in cold]
    all_warm = [r for r in rows if not r['detail'].get('scripts_fetched')]
    # Record page body transfers separately. CDN/client cache entries are per
    # URL, and cached or unobserved scripts say nothing about that document key.
    full_page = [r for r in all_warm if (r['detail'].get('html_kb') or 0) >= 40]
    doc_probes = {name: _probe_document(url) for name, url in dashboard_urls.items()}
    worker_probes = {name: _probe_worker(url) for name, url in dashboard_urls.items()}
    sw_nav = [r for r in rows if isinstance(r['detail'].get('sw_ms'), (int, float))]
    # WebKit can mark workerStart before a restored registration's script is
    # evaluated, even if the script defines no fetch handler. Keep these
    # timings in evidence and gate on recurring delays of at least 50 ms.
    sw_delays = [r for r in sw_nav if r['detail']['sw_ms'] >= SW_DELAY_MS]
    warm_p95 = _pct(warm_ms, 95)
    all_ms = warm_ms + cold_ms
    all_p95 = _pct(all_ms, 95)
    recent_ms = [r['detail']['recent_sessions_ms'] for r in rows_ccc
                 if isinstance(r['detail'].get('recent_sessions_ms'), (int, float))]
    recent_p95 = _pct(recent_ms, 95)
    reasons = []
    if len(all_ms) >= MIN_N and all_p95 > P95_MS:
        reasons.append(f'CCC-attributable boot p95 {all_p95:.0f} ms > {P95_MS}')
    if len(warm_ms) >= MIN_N and warm_p95 > P95_MS:
        reasons.append(f'warm p95 {warm_p95:.0f} ms > {P95_MS}')
    for name, probe in doc_probes.items():
        if probe['status'] == 'fail':
            reasons.append(f'{name} failed same-URL dashboard document revalidation')
    for name, probe in worker_probes.items():
        if probe['status'] == 'fail':
            reasons.append(f"{name} dashboard service worker failed inspection: {probe['reason']}")
    if len(sw_delays) >= SW_MIN_N:
        reasons.append(f'{len(sw_delays)} boots spent at least {SW_DELAY_MS} ms on service-worker startup')
    if len(net_bound) >= 3 and len(net_bound) > NET_SHARE * len(rows):
        reasons.append(f'{len(net_bound)}/{len(rows)} boots network-bound '
                       f'(>= {NET_MS} ms network on one request)')
    pending = len(all_ms) < MIN_N or any(
        probe['status'] == 'pending' for probe in (*doc_probes.values(), *worker_probes.values())
    )
    if recent_only:
        # The workspace's existing watch still owns the full startup gate.
        # The recent search watch needs its own qualifying sample count.
        reasons = []
        pending = len(recent_ms) < MIN_N
        if not pending and recent_p95 > P95_MS:
            reasons.append(f'recent sessions p95 {recent_p95:.0f} ms > {P95_MS}')
    status = 'fail' if reasons else ('pending' if pending else 'pass')

    def brief(r):
        d = r['detail']
        document = {k: d[k] for k in ('html_fetch_ms', 'html_request_ms', 'html_parser_ms',
                                      'html_server_ms', 'html_server_cache') if k in d}
        return {'ts': r.get('ts'), 'ms': r.get('ms'), 'boot_id': r.get('boot_id'),
                **{k: d.get(k) for k in ('client', 'standalone', 'html_ms', 'ttfb_ms', 'html_kb',
                                         'html_status', 'hidden_ms', 'wall_ms', 'sw_ms', 'conn_ms', 'scripts', 'scripts_fetched',
                                         'script_transfer_kb', 'scripts_end_ms', 'dcl_ms', 'recent_sessions_ms')},
                **document,
                'net': r.get('_net')}

    def slowest(rs):
        return [brief(r) for r in sorted(rs, key=lambda r: -float(r.get('ms') or 0))[:5]]

    return {'status': status, 'real_data': bool(recent_ms if recent_only else rows), 'evidence': {
        'commit': commit, 'window_hours': 24,
        'reasons': reasons,
        'all': {'n': len(all_ms), 'minimum': MIN_N, 'p50_ms': _pct(all_ms, 50), 'p95_ms': all_p95,
                'p95_budget_ms': P95_MS, 'scope': 'CCC-attributable (network-bound boots excluded)'},
        'recent_sessions': {
            'n': len(recent_ms), 'of': len(rows_ccc), 'minimum': MIN_N,
            'p95_ms': recent_p95, 'p95_budget_ms': P95_MS,
            'scope': 'foreground recent title search offered before the workspace',
        },
        'warm': {'n': len(warm_ms), 'minimum': MIN_N, 'p50_ms': _pct(warm_ms, 50),
                 'p95_ms': warm_p95, 'p95_budget_ms': P95_MS, 'full_page_boots': len(full_page),
                 'slowest': slowest(warm)},
        'documents': {'probes': doc_probes, 'script_warm_count': len(all_warm),
                      'large_transfers': slowest(full_page)},
        'cold': {'n': len(cold_ms), 'p95_ms': _pct(cold_ms, 95), 'slowest': slowest(cold)},
        'network_bound': {'n': len(net_bound), 'of': len(rows), 'threshold_ms': NET_MS,
                          'fail_share': NET_SHARE, 'boots': slowest(net_bound)},
        'sw_navigation_boots': len(sw_nav),
        'service_worker': {
            'probes': worker_probes,
            'delay_threshold_ms': SW_DELAY_MS,
            'minimum': SW_MIN_N,
            'delayed_boots': len(sw_delays),
            'max_ms': max((r['detail']['sw_ms'] for r in sw_nav), default=None),
            'slowest': [brief(r) for r in sorted(sw_nav, key=lambda r: -r['detail']['sw_ms'])[:5]],
        },
        'filters': ('deployed >= commit, perf_gate._steady_reason, detail.scripts_fetched present; '
                    'network-bound = same-boot list_read rt conn + (req_wait - server_ms), or page conn_ms, >= 1000 ms, '
                    'or an HTML/script body slower than the 440 KiB/s design link whose bytes would still finish under the budget')}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--recent-only', action='store_true',
                        help='gate the early recent-title search instead of full startup')
    parser.add_argument('--dashboard', nargs=2, action='append', required=True, metavar=('NAME', 'URL'))
    parser.add_argument('--repo', default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--events', default=str(perf_gate.DEFAULT_EVENTS))
    args = parser.parse_args()
    print(json.dumps(check(args.events, args.repo, args.commit, dict(args.dashboard),
                           recent_only=args.recent_only)))


if __name__ == '__main__':
    main()
