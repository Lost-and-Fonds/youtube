"""Black-box proof. Pass Core checkout, unpacked package, new evidence directory."""
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import sys
import time

from upstream import Upstream, WEB, CDN, CHANNEL, MEDIA, VIDEO, entry

CORE, PACKAGE, ROOT = [Path(arg).resolve() for arg in sys.argv[1:]]
sys.path.insert(0, str(CORE / 'tests'))  # test infrastructure only, not the package
from acceptance import BIN, database, cli, reply, await_state, run as command
from custody_acceptance import Vault, stopped, reap, sha512
from discovery_acceptance import pages
from filesystem_custody_cutover import decisions
from plugin_capacity_acceptance import configure_cgroup, group_limits
from publication_acceptance import physical, object_path, identities

DOMAIN = 'youtube.com/channel-uploads-v1'
BASE = 'https://' + WEB
SELECTOR = '64dc23fcd1838b1c085d20b4e60c63add7d8847f93348f58f28dc91ddf9a07cf'


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


def save(name, data):
    (ROOT / (name + '.json')).write_text(json.dumps(data, indent=2) + '\n')


def revision_of(package):
    # Recompute Core's exact package identity independently, including executable bits.
    tree = hashlib.sha256(b'stashd-rust-package-v1\0')
    assert {p.name for p in package.iterdir()} == {
        'stashd-plugin.json', 'youtube-input', 'parse.php', 'YouTubeParser.php', 'acquire.py', 'history.py', 'sdk.commit',
        'deno', 'deno.LICENSE'}
    assert (package / 'deno').stat().st_mode & 0o100
    assert hashlib.sha256((package / 'deno').read_bytes()).hexdigest() == (
        'ce6a052beb97c2b92de67077e3f3924ba7c9661ede0d8dc2f66a116a3c841f21')
    for path in sorted(package.iterdir()):
        assert path.is_file() and not path.is_symlink()
        name = path.name.encode()
        tree.update(len(name).to_bytes(8, 'big') + name)
        tree.update(b'x' if path.stat().st_mode & 0o111 else b'f')
        tree.update(hashlib.sha256(path.read_bytes()).digest())
    return tree.hexdigest()


def install(url, deployment, policy):
    vault = Vault(ROOT / 'vault', BIN, url)
    store, grants = ROOT / 'store', ROOT / 'grants'
    for folder in (store, grants):
        folder.mkdir(mode=0o700)
    lock = ROOT / 'worker.lock'
    lock.write_text(str(deployment) + '\n')
    env = vault.env
    env.update(STASHD_PLUGIN_ROOT=str(store), STASHD_PLUGIN_HTTP_GRANTS=str(grants),
               STASHD_PLUGIN_CGROUP=str(deployment), STASHD_OPERATIONS_LOCK=str(lock),
               STASHD_PLUGIN_HELPERS='python3')
    cli(env, 'migrate', '--force')
    revision = revision_of(PACKAGE)
    installed = reply(env, 'plugin:install', str(PACKAGE))
    assert installed['revision'] == revision == revision_of(store / revision)
    assert installed['id'] == 'youtube' and installed['components'] == ['input']
    grant = grants / revision / 'input' / 'http.json'
    grant.parent.mkdir(parents=True)
    grant.write_text(encoded(policy))
    grant.chmod(0o600)
    selected = ('youtube', revision, 'input')
    assert reply(env, 'input:external', *selected, 'can-resolve', 'https://example.org/channel/' + CHANNEL)['result'] is False
    configured = reply(env, 'input:create-external', *selected, BASE + '/channel/' + CHANNEL, '--producer-namespace', DOMAIN)
    assert configured['resolved'] == CHANNEL and configured['revision'] == revision
    sdk = (PACKAGE / 'sdk.commit').read_text().strip()
    assert sdk == '6684478222dfab3b8061a9574a19ab7db0a886de'
    tools = {name: hashlib.sha256(Path('/usr/bin', name).read_bytes()).hexdigest()
             for name in ('php', 'yt-dlp')}
    assert tools['yt-dlp'] == SELECTOR
    save('install', dict(package=installed, input=configured, sdk=sdk, tools=tools,
                         binary=hashlib.sha256(BIN.read_bytes()).hexdigest(),
                         files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in PACKAGE.iterdir()}))
    return vault, configured['id'], grant


def discover(vault, source, upstream, label):
    env = vault.env
    run = reply(env, 'input:discover', source, '--intent', 'refresh')['run_id']
    work = reply(env, 'operations:work')
    status = reply(env, 'input:discovery', run)
    rows = pages(env, 'input:discoveries', run)
    outcome = reply(env, 'operations:status', work['assignment_id'])
    print(label, run, status['status'], outcome['state'], flush=True)
    save(label + '-discovery', dict(status=status, items=rows, outcome=outcome))
    assert outcome['state'] == 'completed' and status['coverage'], outcome
    assert status['coverage']['kind'] == 'indeterminate' and status['batches'] == 1
    assert status['status'] == 'finished' and status['items'] == len(rows)
    assert sorted(r['observation']['id'] for r in rows) == sorted(upstream.videos)
    for row in rows:
        obs = row['observation']
        video = obs['id']
        assert video in upstream.videos and row['source_id'] == digest(video)
        assert obs['reference'] == BASE + '/watch?v=' + video
        facet, = obs['metadata']
        assert facet['schema'] == 'urn:stashd:youtube:atom:1'
        assert json.loads(facet['json']) == entry(video, upstream.changed)
    reply(env, 'input:acquire', run)
    return run, {row['source_id']: row for row in rows}


def verify(vault, sql, source, run, discovered, row, version, changed, label):
    assert row['status'] == 'preserved', row
    sid = row['source_id']
    uri = discovered[sid]['item_uri']
    video = discovered[sid]['observation']['id']
    pin = row['result']['item']
    item_id = identities(uri, '')[0]
    assert pin == {'object_id': item_id, 'version': version}
    physical(vault.root, item_id, version)
    document = json.loads((object_path(vault.root, item_id) / version / 'content/item.json').read_bytes())
    assert document['uri'] == uri and len(document['pins']) == 2
    assert document['transaction']['id'] == row['result']['transaction_id'] == row['id']
    marker = document['metadata']['stashd.custody.capture']
    assert marker['scope'] == row['id'] and marker['terminal']['outcome'] == 'complete'
    assert marker['contract'] == 'stashd:plugin@0.20.0'
    producer = 'external/v0.20/' + digest(encoded(['youtube', 'input', DOMAIN]))
    observation = sql(f"SELECT coalesce(first_observation,observation)::text FROM discovery_items WHERE run_id='{run}' AND source_id='{sid}'")
    assert json.loads(observation) == discovered[sid]['observation']
    selection = digest(encoded([source, CHANNEL, video, digest(observation)]))
    assert marker['binding'] == dict(item=uri, producer=producer, source=selection), marker['binding']
    expected = entry(video, changed)
    provenance = dict(channel=CHANNEL, video=video, reference=BASE + '/watch?v=' + video,
                      tracks={'media': dict(format='18', height=360, last_modified='1730000000000000',
                                            bytes=len(MEDIA[video]))}, yt_dlp_sha256=SELECTOR)
    description = 'Description for ' + video
    metadata = dict(source=provenance, feed=expected, title=expected['title'], description=description,
                    author='Fixture author', duration=None)
    assert marker['capture_basis'] == 'youtube/2/' + digest(encoded([provenance, expected, expected['title'], description, None]))
    events = decisions(vault, row['id'])
    accepts = [e['accepted'] for e in events if e['kind'] == 'accept']
    assert len(accepts) == len(marker['components']) == 2
    assert sum(e['kind'] == 'settle-acquisition' for e in events) == 1
    pins = {p['object_id']: p['version'] for p in document['pins']}
    exports = {}
    for kind, content in [('media', MEDIA[video]), ('metadata', encoded(metadata).encode())]:
        key = dict(asset=kind, component=kind)
        asset_key = 'acquisition.v020.' + digest(encoded([producer, kind]))
        asset = identities(uri, asset_key)[1]
        assert pins[asset] == version
        record = reply(vault.env, 'asset:inspect', asset, version)
        assert record['transaction'] == document['transaction'] and record['item_uri'] == uri
        assert record['asset_key'] == asset_key
        inventory = physical(vault.root, asset, version)
        logical = 'component-' + digest(kind)
        checksum = sha512(content)
        assert inventory['versions'][version]['state'][checksum] == [logical]
        paths = inventory['manifest'][checksum]
        assert len(paths) == 1  # unchanged payloads are physically deduplicated
        if kind == 'media' or not (changed and video == VIDEO):
            assert paths[0].startswith('v1/'), paths
        component, = [c for c in marker['components'] if c['key'] == key]
        accepted, = [a for a in accepts if a['receipt']['key'] == key]
        receipt = accepted['receipt']
        assert component['receipt'] == receipt['id'] and component['attempt'] == accepted['prepared']['request']['grant']['attempt']
        assert component['file'] == logical and component['asset_id'] == asset
        assert component['sha512'] == checksum == receipt['evidence']['digest']
        assert int(component['size_bytes']) == len(content) == receipt['evidence']['size']
        assert component['media_type'] == ('video/mp4' if kind == 'media' else 'application/json')
        facet, = component['metadata']
        assert facet['schema'] == 'urn:stashd:youtube:capture:2' and json.loads(facet['json']) == provenance
        path = ROOT / 'exports' / f'{label}-{video}-{kind}'
        reply(vault.env, 'asset:export', asset, version, logical, str(path))
        assert path.read_bytes() == content
        exports[kind] = dict(asset=asset, version=version, sha512=checksum, physical=paths[0], receipt=receipt['id'])
    assert 'not-archival' not in encoded(document)
    return dict(item=pin, video=video, exports=exports, row=row, journal=[e['kind'] for e in events])


def session_policy(policy):
    return dict(policy, helper_credential=dict(slot='youtube-cookies', id='test-reference', program='python3',
                args=['-ISB', '/plugin/acquire.py', 'extract'], environment='STASHD_CREDENTIAL_YOUTUBE_COOKIES'))


def session_file(grant, value):
    target = grant.with_name('youtube-cookies.helper')
    temporary = target.with_suffix('.new')
    temporary.touch(mode=0o600)
    temporary.write_text('# Netscape HTTP Cookie File\n' + ''.join(
        f'.youtube.com\tTRUE\t/\tTRUE\t2147483647\t{name}\t{value}\n' for name in ('SAPISID', 'LOGIN_INFO')))
    temporary.replace(target)
    return target


def history(vault, sql, source, upstream, grant, policy):
    earlier = []
    histories = {}
    for label, version in [('initial', 'v1'), ('repeat', 'v2'), ('edited', 'v3')]:
        upstream.changed = label == 'edited'
        upstream.session = None if upstream.changed else 'synthetic-secret-' + label
        upstream.authenticated.clear()
        if upstream.session:
            session_file(grant, upstream.session)
            grant.write_text(encoded(session_policy(policy)))
        else:
            grant.write_text(encoded(policy))
            grant.with_name('youtube-cookies.helper').unlink()
        start = len(upstream.requests)
        run, discovered = discover(vault, source, upstream, label)
        for _ in discovered:
            print(reply(vault.env, 'operations:work'), flush=True)
        rows = pages(vault.env, 'input:acquisitions', run)
        status = reply(vault.env, 'input:admission', run)
        assert status['status'] == 'complete' and len(rows) == status['settled'] == 2, (status, rows)
        assert {row['source_id'] for row in rows} == set(discovered)
        if upstream.session:
            assert upstream.authenticated.count('/watch') == 2 and '/youtubei/v1/player' in upstream.authenticated
        assert sorted(path for host, path in upstream.requests[start:] if host == CDN) == sorted(
            '/videoplayback?id=' + video + '&itag=18' for video in MEDIA)
        results = [verify(vault, sql, source, run, discovered, row, version, upstream.changed, label) for row in rows]
        save(label, results)
        for result in results:
            video = result['video']
            item = result['item']['object_id']
            item_path = object_path(vault.root, item) / version / 'content/item.json'
            histories.setdefault(video, []).append((item, item_path, item_path.read_bytes()))
            for kind, witness in result['exports'].items():
                earlier.append((label, video, kind, witness))
        # Reconciliation is replay, not a fresh acquisition.
        for row in rows:
            cli(vault.env, 'input:reconcile-acquisition', row['assignment_id'])
        assert pages(vault.env, 'input:acquisitions', run) == rows
    for snapshots in histories.values():
        assert len(snapshots) == 3 and len({item for item, _, _ in snapshots}) == 1
        assert all(path.read_bytes() == raw for _, path, raw in snapshots)
    for label, video, kind, witness in earlier:
        export = ROOT / 'exports' / f'{label}-{video}-{kind}'
        historical = export.with_suffix('.historical')
        reply(vault.env, 'asset:export', witness['asset'], witness['version'], 'component-' + digest(kind), str(historical))
        assert historical.read_bytes() == export.read_bytes()
    print('PASS unchanged payload repeat, corrected metadata, historical exports and pins', flush=True)


def one(vault, run):
    row, = pages(vault.env, 'input:acquisitions', run)
    return row


def drained(group):
    return 'populated 0' in (group / 'cgroup.events').read_text() and not (group / 'cgroup.procs').read_text().strip()


def interruption(vault, sql, source, upstream, group):
    env = vault.env
    upstream.videos = [VIDEO]
    upstream.fault = 'interrupt'
    start = len(upstream.requests)
    run, discovered = discover(vault, source, upstream, 'recovery')
    original = one(vault, run)
    scope = original['id']
    with vault.process('operations:work') as worker:
        # The provider cannot ask for oEmbed until the media checkpoint
        # response and reservation drop have both reached the guest.
        assert upstream.ack.wait(10), (upstream.requests[start:], one(vault, run))
        facts = vault.submit('inspect', scope=scope)
        assert facts['accepted'] == 1 and 'progressive_terminal' not in facts
        assert not any(e['kind'] == 'settle-acquisition' for e in decisions(vault, scope))
        key = dict(asset='media', component='media')
        receipt = vault.submit('receipt', scope=scope, key=key)
        assert receipt['evidence']['digest'] == sha512(MEDIA[VIDEO])
        assert not drained(group)
        reap(worker, signal.SIGKILL)
        upstream.release.set()
        await_state(lambda: drained(group))
    assert one(vault, run)['result'] is None
    # Death leaves charged private staging allocations. Use the authority,
    # not filesystem deletion, and verify accepted bytes survive collection.
    prepared = vault.journal / 'prepared'
    scratch = list(prepared.glob('.partial-*'))
    assert scratch and all(not (path / 'payload').exists() for path in scratch)
    collected = vault.submit('collect')
    assert collected['removed'] == len(scratch)
    accepted, = prepared.glob('*/payload')
    assert accepted.read_bytes() == MEDIA[VIDEO]
    assert receipt == vault.submit('receipt', scope=scope, key=key)
    upstream.fault = None
    print('Worker killed after guest acknowledgement. Waiting for real leases to expire.', flush=True)
    time.sleep(31)
    print(reply(env, 'operations:work'), flush=True)
    row = one(vault, run)
    assert (row['id'], row['assignment_id']) == (scope, original['assignment_id'])
    result = verify(vault, sql, source, run, discovered, row, 'v4', True, 'recovery')
    assert result['exports']['media']['receipt'] == receipt['id']
    assert result['journal'].count('confirm-resume') == 1
    requests = upstream.requests[start:]
    assert sum(host == CDN for host, _ in requests) == 1
    assert sum(path.startswith('/watch?') for _, path in requests) == 2
    status = reply(env, 'operations:status', row['assignment_id'])
    assert status['state'] == 'completed' and status['demands'][0]['attempts'] == 2
    assert result['journal'].count('activate') == 2 and drained(group)
    save('recovery', dict(result=result, interrupted_receipt=receipt, requests=requests,
                          collected_after_kill=collected, status=status))
    print('PASS recovery preserved acknowledged media once, no repeated download', flush=True)


def negatives(vault, source, upstream, group, grant, policy):
    env = vault.env
    upstream.videos = [VIDEO]
    before = {p: p.read_bytes() for p in vault.root.glob('*/*/*/inventory.json')}
    assert len(before) == 6  # two Items, four Assets
    session_errors = {'missing-session': 'credential-unavailable', 'wrong-command': 'credential-denied',
                      'bad-session': 'authentication', 'mixed-session': 'authentication'}
    for fault in ['cancel', 'offline', 'denied', 'login', 'wrong-video', 'not-media', 'short',
                  'session-rejected', 'session-revoked', *session_errors]:
        upstream.fault = fault
        run, _ = discover(vault, source, upstream, fault)
        row = one(vault, run)
        assignment, scope = row['assignment_id'], row['id']
        start = len(upstream.requests)
        processes = []
        if fault == 'cancel':
            with vault.process('operations:work', pause='acquisition-helper-started') as worker:
                stopped(worker)
                for pid in (group / 'cgroup.procs').read_text().split():
                    proc = Path('/proc') / pid
                    command = (proc / 'cmdline').read_bytes().split(b'\0')[:2]
                    processes.append(dict(pid=pid, name=(proc / 'comm').read_text().strip(),
                                          command=[s.decode() for s in command]))
                assert any(p['command'][0] == '/plugin/youtube-input' for p in processes)
                assert any('/usr/bin/python3' in p['command'] for p in processes), processes
                assert any('--unshare-all' in p['command'] for p in processes), processes
                cli(env, 'operations:cancel', assignment)
                assert vault.submit('inspect', scope=scope)['stopped']
                worker.send_signal(signal.SIGCONT)
                output, errors = worker.communicate(timeout=20)
                assert worker.returncode == 0, (output, errors)
            await_state(lambda: drained(group))
            cli(env, 'input:reconcile-acquisition', assignment)
        else:
            if fault in ('session-rejected', 'session-revoked'):
                upstream.session = 'synthetic-secret-rejection'
                target = session_file(grant, upstream.session)
                if fault == 'session-revoked':
                    upstream.revoke = target.unlink
                grant.write_text(encoded(session_policy(policy)))
            elif fault in session_errors:
                bound = session_policy(policy)
                if fault == 'wrong-command':
                    bound['helper_credential']['args'][-1] = 'download'
                elif fault in ('bad-session', 'mixed-session'):
                    target = session_file(grant, 'synthetic-secret-invalid')
                    if fault == 'bad-session':
                        target.write_text('# Netscape HTTP Cookie File\n')
                    else:
                        with target.open('a') as f:
                            f.write('.example.org\tTRUE\t/\tTRUE\t2147483647\tOTHER\tsynthetic-secret-other\n')
                grant.write_text(encoded(bound))
            elif fault == 'offline':
                grant.write_text(encoded({**policy, 'helper_http': [], 'sparse_memory_filter': None}))
            elif fault == 'denied':
                grant.write_text(encoded({**policy, 'downloads': {}}))
            try:
                print(reply(env, 'operations:work'), flush=True)
            finally:
                grant.write_text(encoded(policy))
                grant.with_name('youtube-cookies.helper').unlink(missing_ok=True)
                upstream.session = upstream.revoke = None
        status = reply(env, 'operations:status', assignment)
        admission = reply(env, 'input:admission', run)
        final = one(vault, run)
        save(fault, dict(row=final, admission=admission, status=status, requests=upstream.requests[start:],
                         descendants=processes, drained=drained(group)))
        expected = 'cancelled' if fault == 'cancel' else 'failed'
        assert status['state'] == admission['status'] == expected, (status, admission, final)
        assert drained(group) and final['result'] is None and final['status'] == expected
        if fault in session_errors:
            assert session_errors[fault] in final['error'] and not upstream.requests[start:], final
        elif fault == 'offline':
            assert not upstream.requests[start:]
        elif fault != 'cancel':
            assert any(path.startswith('/watch?') for _, path in upstream.requests[start:])
        assert sum(host == CDN for host, _ in upstream.requests[start:]) == (fault in {'short', 'not-media'})
        assert not any(path.startswith('/oembed?') for _, path in upstream.requests[start:])
        if fault == 'session-revoked':
            assert 'credential-unavailable' in final['error']
            assert len(upstream.requests[start:]) == 1  # rechecked before the next HTTPS request
        if fault in ('login', 'session-rejected'):
            assert 'authentication' in final['error']
            assert all(host == WEB for host, _ in upstream.requests[start:])
        assert not any(e['kind'] in ['accept', 'settle-acquisition'] for e in decisions(vault, scope))
        assert before == {p: p.read_bytes() for p in vault.root.glob('*/*/*/inventory.json')}
        if expected == 'failed':
            # Failed work remains outstanding until the operator resolves it.
            cli(env, 'operations:cancel', assignment)
            assert one(vault, run)['result'] is None
        print('PASS', fault, final['error'], flush=True)


def adaptive(vault, source, upstream):
    # Split the synthetic clip without transcoding, never use a networked helper.
    for tag, stream in [(134, 'v'), (140, 'a')]:
        path = ROOT / f'{tag}.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-i', 'pipe:0', '-map', '0:' + stream,
                        '-c', 'copy', str(path)], input=MEDIA[VIDEO], check=True)
        upstream.tracks[tag] = path.read_bytes()
    # Valid MP4 free space forces yt-dlp's HTTP downloader across its 10 MiB
    # chunk boundary, without requiring a large checked-in video fixture.
    padding = 11 << 20
    upstream.tracks[134] += padding.to_bytes(4, 'big') + b'free' + bytes(padding - 8)
    prior = {}
    for label in ['split', 'split-repeat']:
        start = len(upstream.requests)
        run, observed = discover(vault, source, upstream, label)
        # Debug-build SHA-512 verification and publication of the multi-range
        # fixture can exceed the CLI smoke-test default of 15 seconds.
        command(str(BIN), 'operations:work', env=vault.env, timeout=90)
        row = one(vault, run)
        assert row['status'] == 'preserved', row
        item = row['result']['item']
        document = reply(vault.env, 'item:inspect', item['object_id'], item['version'])
        assert document['uri'] == observed[digest(VIDEO)]['item_uri']
        pins = {pin['object_id']: pin['version'] for pin in document['pins']}
        assert len(pins) == 2 and set(pins.values()) == {item['version']}
        capture = document['metadata']['stashd.custody.capture']
        receipts = [e['accepted']['receipt'] for e in decisions(vault, row['id']) if e['kind'] == 'accept']
        assert len(receipts) == len(capture['components']) == 3
        components = {c['key']['component']: c for c in capture['components']}
        assert components['video']['asset_id'] == components['audio']['asset_id'] != components['metadata']['asset_id']
        for name, tag in [('video', 134), ('audio', 140), ('metadata', None)]:
            c = components[name]
            asset = c['asset_id']
            version = pins[asset]
            physical_state = physical(vault.root, asset, version)
            path = ROOT / 'exports' / f'{label}-{name}'
            reply(vault.env, 'asset:export', asset, version, c['file'], str(path))
            data = path.read_bytes()
            receipt, = [r for r in receipts if r['id'] == c['receipt']]
            assert sha512(data) == c['sha512'] == receipt['evidence']['digest']
            assert receipt['key'] == c['key'] and receipt['evidence']['size'] == len(data)
            assert physical_state['versions'][version]['state'][c['sha512']] == [c['file']]
            assert len(physical_state['manifest'][c['sha512']]) == 1
            assert prior.setdefault(name, (asset, data)) == (asset, data)
            if tag:
                assert data == upstream.tracks[tag]
            else:
                metadata = json.loads(data)
                assert metadata['source']['video'] == VIDEO and metadata['source']['channel'] == CHANNEL
                assert metadata['source']['tracks']['audio']['format'] == '140'
                assert metadata['source']['tracks']['video']['format'] == '134'
                assert b'not-archival' not in data
        # With Deno available, pinned yt-dlp also probes the TV player config.
        assert [(host, path.partition('?')[0]) for host, path in upstream.requests[start:]] == [
            (WEB, '/feeds/videos.xml'), (WEB, '/watch'), (WEB, '/youtubei/v1/next'), (WEB, '/tv'),
            (WEB, '/youtubei/v1/player'), (WEB, '/youtubei/v1/player'),
            (CDN, '/videoplayback'), (CDN, '/videoplayback'), (CDN, '/videoplayback'), (WEB, '/oembed')]
        assert [path for h, path in upstream.requests[start:] if h == CDN] == [
            f'/videoplayback?id={VIDEO}&itag={tag}' for tag in (134, 134, 140)]
        save(label, dict(row=row, item=document))
    print('PASS adaptive track exports, exact metadata, three receipts and unchanged payload reuse', flush=True)


def main():
    if not __debug__:
        raise RuntimeError('Assertions are the acceptance gates; do not use Python optimisation')
    ROOT.mkdir(mode=0o700)
    (ROOT / 'exports').mkdir()
    deployment = configure_cgroup()
    group_limits(deployment, 32, 512 << 20, 200000)
    group = deployment / digest('youtube')
    group.mkdir()
    group_limits(group, 20, 256 << 20, 100000)
    upstream = Upstream()
    try:
        with upstream.serve(ROOT) as policy, database() as (url, sql):
            vault, source, grant = install(url, deployment, policy)
            with vault.authority():
                history(vault, sql, source, upstream, grant, policy)
                negatives(vault, source, upstream, group, grant, policy)
                interruption(vault, sql, source, upstream, group)
                adaptive(vault, source, upstream)
                assert not list((vault.journal / 'prepared').iterdir())
                revision = revision_of(PACKAGE)
                assert revision == revision_of(ROOT / 'store' / revision)
                assert revision == json.loads((ROOT / 'install.json').read_bytes())['package']['revision']
    finally:
        save('requests', upstream.requests)
        for path in ROOT.rglob('*'):
            if path.is_file() and not path.is_symlink() and path.suffix != '.helper':
                assert b'synthetic-secret-' not in path.read_bytes(), path


if __name__ == '__main__':
    main()
