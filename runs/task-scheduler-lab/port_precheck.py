"""Pilot operator probe: one TCP connect, no payload, no listener, no retries."""
import ipaddress
import json
import socket
import sys

PORT = 18443


def check(target, connect=socket.create_connection):
    ip = ipaddress.IPv4Address(target)
    if ip not in ipaddress.IPv4Network('100.64.0.0/10'):
        raise ValueError('expected verified tailnet IPv4')
    try:
        with connect((str(ip), PORT), timeout=3):
            result = 'connected'
    except ConnectionRefusedError:
        result = 'refused'
    except TimeoutError:
        result = 'timeout'
    except OSError:
        result = 'transport_error'
    return {'port': PORT, 'tcp': result, 'effective_acl': 'unverified', 'deployment': 'blocked'}


if __name__ == '__main__':
    print(json.dumps(check(sys.argv[1])))
