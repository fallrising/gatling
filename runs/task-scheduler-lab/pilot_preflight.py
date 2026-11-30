"""Read tailscale status --json on stdin. Never emit the private inventory."""
import argparse
import json
import sys
from pathlib import Path

# These are deployment functions, not hostnames. Never infer stable IDs from names.
ROLES = ('scheduler', 'remote-worker')


def inspect(status, bindings):
    if not isinstance(bindings, dict) or set(bindings) - set(ROLES):
        raise ValueError('bindings schema')
    ids = list(bindings.values())
    if any(not isinstance(v, str) or not v.strip() for v in ids) or len(ids) != len(set(ids)):
        raise ValueError('bindings must be distinct stable IDs')
    nodes = [status['Self'], *(status.get('Peer') or {}).values()]
    roles = {}
    for role in ROLES:
        if role in bindings:
            matches = [n for n in nodes if n.get('ID') == bindings[role]]
        else:
            matches = [n for n in nodes if role in ((n.get('HostName') or '').lower(),
                       (n.get('DNSName') or '').split('.')[0].lower())]
        if not matches: state = 'not_visible'
        elif len(matches) != 1: state = 'ambiguous'
        elif role not in bindings: state = 'name_only_unconfirmed'
        elif matches[0].get('Online') is not True: state = 'not_online'
        elif not matches[0].get('TailscaleIPs'): state = 'no_address'
        else: state = 'bound_online'
        roles[role] = state
    running = status.get('BackendState') == 'Running'
    return {'daemon_running': running, 'roles': roles,
            'inventory_matched': running and all(v == 'bound_online' for v in roles.values()),
            'effective_acl': 'not_verified', 'deployment': 'blocked'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bindings', type=Path, help='private JSON: approved role to stable node ID')
    args = p.parse_args()
    try:
        report = inspect(json.load(sys.stdin), json.loads(args.bindings.read_text()) if args.bindings else {})
    except (OSError, KeyError, TypeError, AttributeError, ValueError):
        sys.exit('Invalid or unavailable inventory/bindings; deployment blocked')
    print(json.dumps(report, sort_keys=True))
    # Exit status describes inventory only; it cannot authorize deployment.
    sys.exit(0 if report['inventory_matched'] else 2)
