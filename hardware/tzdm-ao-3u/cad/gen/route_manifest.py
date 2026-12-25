#!/usr/bin/env python3
"""Record and check which DSN the committed freerouting sessions were made from.

    route_manifest.py verify PASS1_LOG PASS1_SES KICAD_OPEN MAX_OPEN
    route_manifest.py write ROUTE_DIR PASS1_DSN PASS1_LOG KICAD_OPEN
    route_manifest.py check ROUTE_DIR PASS1_DSN
    route_manifest.py sessions ROUTE_DIR
The DSN's first line holds the export path, so the hash skips it. Part-number fields (PN "...") carry only the
schematic value, which the router never reads, so the hash skips them too: a value-only change keeps the session. The jack counts by its first
footprint name, because the placed board gives it the pads of the session (hardware/shared/gen/jack_pads.py).
"""
import hashlib
import json
import re
import sys
from pathlib import Path


def dsn_hash(path):
    lines = Path(path).read_text().splitlines(keepends=True)
    body = re.sub(r' \(PN (?:"[^"]*"|[^()\s]+)\)', '', ''.join(lines[1:]))
    body = body.replace('Jack_3.5mm_HOAUC_PJ301CM', 'Jack_3.5mm_QingPu_WQP518MA')
    return hashlib.sha256(body.encode()).hexdigest()


def best(log):
    vals = [int(x.split()[-1]) for x in Path(log).read_text().splitlines() if x.startswith('pass ')]
    return min(vals) if vals else None


def final(log):
    """'best incomplete N' from the driver's last line, or None if the run did not finish."""
    lines = Path(log).read_text().splitlines()
    if not lines or not lines[-1].startswith('best incomplete '):
        return None
    return int(lines[-1].split()[-1])


def verify(log, ses, kicad_open, max_open):
    """Refuse a session from a failed or truncated run, or one KiCad sees as worse."""
    b, f = best(log), final(log)
    if f is None or b is None:
        sys.exit(f'route: {log} has no complete driver result; session rejected')
    if f != b:
        sys.exit(f'route: driver reported {f} open but its best pass had {b}; session rejected')
    if not Path(ses).is_file() or Path(ses).stat().st_size == 0:
        sys.exit(f'route: {ses} missing or empty; session rejected')
    if int(kicad_open) > int(max_open):
        sys.exit(f'route: KiCad sees {kicad_open} unconnected after import (limit {max_open}); session rejected')


def main(argv):
    if argv[1] == 'verify':
        verify(*argv[2:6])
        return
    cmd, rdir = argv[1], Path(argv[2])
    man = rdir / 'route.json'
    if cmd == 'write':
        sessions = ['pass1.ses']
        data = {'pass1_dsn_sha256': dsn_hash(argv[3]), 'sessions': sessions,
                'router': 'freerouting 2.1.0 via frdriver/Ao3uRoute.java, 2 threads',
                'pass1_best_incomplete': best(argv[4]),
                'kicad_unconnected_before_fixups': int(argv[5]),
                'open_after_router': 'completed by route.py FIXUPS',
                'session_sha256': {s: hashlib.sha256((rdir / s).read_bytes()).hexdigest() for s in sessions}}
        man.write_text(json.dumps(data, indent=1, sort_keys=True) + '\n')
    elif cmd == 'check':
        data = json.loads(man.read_text())
        if data['pass1_dsn_sha256'] != dsn_hash(argv[3]):
            sys.exit('route: placement or routing rules changed since cad/route/ was made; run route.sh')
        for s, h in data['session_sha256'].items():
            if hashlib.sha256((rdir / s).read_bytes()).hexdigest() != h:
                sys.exit(f'route: {s} does not match route.json')
    elif cmd == 'sessions':
        for s in json.loads(man.read_text())['sessions']:
            print(rdir / s)


if __name__ == '__main__':
    main(sys.argv)
