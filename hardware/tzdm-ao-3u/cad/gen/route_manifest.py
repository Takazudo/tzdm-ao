#!/usr/bin/env python3
"""Record and check which DSN the committed freerouting sessions were made from.

    route_manifest.py write ROUTE_DIR PASS1_DSN PASS1_LOG
    route_manifest.py check ROUTE_DIR PASS1_DSN
    route_manifest.py sessions ROUTE_DIR
The DSN's first line holds the export path, so the hash skips it.
"""
import hashlib
import json
import sys
from pathlib import Path


def dsn_hash(path):
    lines = Path(path).read_text().splitlines(keepends=True)
    return hashlib.sha256(''.join(lines[1:]).encode()).hexdigest()


def best(log):
    vals = [int(x.split()[-1]) for x in Path(log).read_text().splitlines() if x.startswith('pass ')]
    return min(vals) if vals else None


def main(argv):
    cmd, rdir = argv[1], Path(argv[2])
    man = rdir / 'route.json'
    if cmd == 'write':
        sessions = ['pass1.ses']
        data = {'pass1_dsn_sha256': dsn_hash(argv[3]), 'sessions': sessions,
                'router': 'freerouting 2.1.0 via frdriver/Ao3uRoute.java, 2 threads',
                'pass1_best_incomplete': best(argv[4]),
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
