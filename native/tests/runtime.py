"""Run inside a disposable helper sandbox, with /plugin mounted read-only."""
import io
import json
import os
import runpy
import socket
import struct
import sys

if not __debug__ or 'STASHD_CREDENTIAL_YOUTUBE_COOKIES' in os.environ or 'STASHD_HTTP_FD' in os.environ:
    raise RuntimeError('Use an empty offline test sandbox, without a real grant')

# Supply a synthetic credential and an inheritable broker descriptor just as
# the supervisor does. Refuse the first extraction request. No DNS or server.
peer, helper = socket.socketpair()
fd = helper.detach()
os.set_inheritable(fd, True)
os.environ['STASHD_HTTP_FD'] = str(fd)
os.environ['STASHD_CREDENTIAL_YOUTUBE_COOKIES'] = '# Netscape HTTP Cookie File\n' + ''.join(
    f'.youtube.com\tTRUE\t/\tTRUE\t2147483647\t{name}\tsynthetic-only-marker\n'
    for name in ['SAPISID', 'LOGIN_INFO'])
response = b'{"error":"credential-denied"}'
peer.sendall(struct.pack('!I', len(response)) + response)
peer.shutdown(socket.SHUT_WR)
launches = []


def observe(event, args):
    if event == 'subprocess.Popen':
        executable, argv, _, env = args
        if executable == '/plugin/deno':
            launches.append((argv, dict(os.environ if env is None else env), os.get_inheritable(fd)))
    if event in ('socket.connect', 'socket.getaddrinfo'):
        raise RuntimeError('Unexpected network use')


sys.addaudithook(observe)
sys.argv = ['/plugin/acquire.py', 'extract']
sys.stdin = io.StringIO(json.dumps(dict(id='RedVideo001', channel='UC0123456789abcdefghijKL', session=True)))
sys.stdout = io.StringIO()
runpy.run_path(sys.argv[0], run_name='__main__')
assert json.loads(sys.stdout.getvalue()) == {'error': 'credential-denied'}
assert launches and any('--version' in argv for argv, _, _ in launches)
for argv, env, inheritable in launches:
    assert not inheritable and 'STASHD_HTTP_FD' not in env
    assert 'STASHD_CREDENTIAL_YOUTUBE_COOKIES' not in env
    assert 'synthetic-only-marker' not in repr((argv, env))
    assert env['DENO_NO_UPDATE_CHECK'] == '1'
command, = [argv for argv, _, _ in launches if argv[1] == 'run']
assert {'--no-remote', '--no-npm', '--cached-only', '--no-prompt', '--v8-flags=--jitless'} <= set(command)
assert not any(arg.startswith('--allow') or arg == '-A' for arg in command)
with peer, peer.makefile('rb') as wire:
    size, = struct.unpack('!I', wire.read(4))
    request = json.loads(wire.read(size))
    assert request['url'].startswith('https://www.youtube.com/watch?')
    assert 'synthetic-only-marker' in dict(request['headers'])['cookie']
    assert not wire.read(1)
print('PASS local EJS execution; Deno received neither session nor broker', file=sys.__stdout__)
