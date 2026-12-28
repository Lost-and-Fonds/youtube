"""Discovery-only installed package acceptance. Never admits acquisition."""
import json
import shutil
import time
from datetime import datetime
from urllib.parse import urlsplit, parse_qs

from channel import (BASE, BIN, CHANNEL, DOMAIN, PACKAGE, ROOT, Upstream, command, configure_cgroup,
                     database, digest, encoded, group_limits, install, pages, reply, save)
from upstream import API, SECOND, VIDEO, WEB

PLAYLIST = 'UU' + CHANNEL[2:]
IDS = [VIDEO, SECOND] + [f'Video{i:06d}' for i in range(105)]


def response(data):
    return 200, 'application/json', json.dumps(data).encode()


class Listing(Upstream):
    fault = None
    grid = True

    def browse(self, request):
        assert request['context']['client']['clientName'] == 'WEB'
        first = 'browseId' in request
        if first:
            assert request['browseId'] == 'VL' + PLAYLIST
        else:
            assert request['continuation'] == 'page-two'
        rows = []
        for video in (IDS[:100] if first else IDS[99:]):  # overlap
            author = dict(browseEndpoint=dict(browseId=CHANNEL))
            if self.grid:
                text = dict(content='Author', commandRuns=[dict(onTap=dict(innertubeCommand=author))])
                info = dict(metadataRows=[dict(metadataParts=[dict(text=text)])])
                metadata = dict(title=dict(content=video), metadata=dict(contentMetadataViewModel=info))
                rows.append(dict(lockupViewModel=dict(contentType='LOCKUP_CONTENT_TYPE_VIDEO', contentId=video,
                                                      metadata=dict(lockupMetadataViewModel=metadata))))
            else:
                rows.append(dict(playlistVideoRenderer=dict(videoId=video, title=dict(simpleText=video),
                            shortBylineText=dict(runs=[dict(text='Author', navigationEndpoint=author)]))))
        if first or self.fault == 'loop':
            endpoint = dict(continuationCommand=dict(token='page-two'))
            if self.grid:
                rows.append(dict(continuationItemViewModel=dict(continuationCommand=dict(innertubeCommand=endpoint))))
            else:
                rows.append(dict(continuationItemRenderer=dict(continuationEndpoint=endpoint)))
        if first:
            content = dict(playlistVideoListRenderer=dict(playlistId=PLAYLIST, contents=rows))
            section = dict(itemSectionRenderer=dict(contents=rows if self.grid else [content]))
            tab = dict(tabRenderer=dict(selected=True, content=dict(sectionListRenderer=dict(contents=[section]))))
            return response(dict(contents=dict(twoColumnBrowseResultsRenderer=dict(tabs=[tab]))))
        return response(dict(onResponseReceivedActions=[dict(appendContinuationItemsAction=dict(continuationItems=rows))]))

    def get(self, host, path):
        if host != API:
            assert host == WEB and path.startswith('/feeds/')
            if self.fault == 'atom-503':
                return 503, 'text/plain', b'temporarily unavailable'
            return super().get(host, path)
        assert 'secret' not in path
        url = urlsplit(path)
        query = parse_qs(url.query)
        if url.path == '/youtube/v3/channels':
            assert query == {'part': ['contentDetails'], 'id': [CHANNEL]}
            return response(dict(items=[dict(id=CHANNEL, contentDetails=dict(relatedPlaylists=dict(uploads=PLAYLIST)))]))
        assert url.path == '/youtube/v3/playlistItems'
        assert query['playlistId'] == [PLAYLIST] and query['maxResults'] == ['50']
        index = int(query.get('pageToken', ['0'])[0].split('/')[0])
        if index and self.fault == 'bad':
            return response({'items': [], 'nextPageToken': None})
        items = []
        for video in IDS[index:index + 50]:
            snippet = dict(playlistId=PLAYLIST, title=video, videoOwnerChannelId=CHANNEL, resourceId=dict(videoId=video))
            if video == SECOND and self.fault == 'private':
                snippet['title'] = 'Private video'
            items.append(dict(snippet=snippet, contentDetails=dict(videoId=video, videoPublishedAt='2026-01-01T00:00:00Z')))
        data = dict(items=items, pageInfo=dict(totalResults=len(IDS)))
        if index + len(items) < len(IDS):
            data['nextPageToken'] = f'{index+50}/+&='
        return response(data)


def exercise(vault, source, grant, upstream, policy):
    env = vault.env
    known = {}

    def discover(label, intent, expected, batches, coverage):
        run = reply(env, 'input:discover', source, '--intent', intent)['run_id']
        work = reply(env, 'operations:work')
        outcome = reply(env, 'operations:status', work['assignment_id'])
        status = reply(env, 'input:discovery', run)
        rows = pages(env, 'input:discoveries', run)
        save(label, dict(status=status, rows=rows, outcome=outcome))
        assert status['batches'] == batches, (status, outcome)
        if coverage:
            assert status['status'] == 'finished' and status['coverage']['kind'] == coverage, status
            assert outcome['state'] == 'completed' and not status['continuation']
        else:
            assert not status['coverage'] and outcome['state'] != 'completed', (status, outcome)
            assert bool(status['continuation']) == bool(batches)
        assert len(rows) == len(expected) and {r['observation']['id'] for r in rows} == set(expected)
        for row in rows:
            video = row['observation']['id']
            assert row['source_id'] == digest(video) and row['observation']['reference'] == BASE + '/watch?v=' + video
            assert known.setdefault(video, row['item_uri']) == row['item_uri']
        print('PASS', label, len(rows), flush=True)
        return run

    # A transient feed failure commits nothing. Retry the same Demand, not a
    # second discovery or an implicit full listing.
    upstream.fault = 'atom-503'
    admission = reply(env, 'input:discover', source, '--intent', 'refresh')
    run, assignment = admission['run_id'], admission['assignment_id']
    assert reply(env, 'operations:work')['assignment_id'] == assignment
    status = reply(env, 'input:discovery', run)
    assert not status['coverage'] and status['items'] == status['batches'] == 0
    demand, = reply(env, 'operations:status', assignment)['demands']
    assert demand['last_failure']['kind'] == 'retryable' and demand['attempts'] == 1
    delay = datetime.fromisoformat(demand['available_at']).timestamp() - time.time()
    assert delay < 15
    time.sleep(max(0, delay) + 0.1)
    upstream.fault = None
    assert reply(env, 'operations:work')['assignment_id'] == assignment
    recovered = reply(env, 'operations:status', assignment)
    assert recovered['state'] == 'completed' and recovered['demands'][0]['attempts'] == 2
    assert recovered['demands'][0]['id'] == demand['id']
    status = reply(env, 'input:discovery', run)
    assert status['coverage']['kind'] == 'indeterminate' and status['items'] == len(upstream.videos)
    assert len(upstream.requests) == 2 and all(p.startswith('/feeds/') for _, p in upstream.requests)
    print('PASS atom-503 same-Demand recovery', flush=True)
    discover('atom', 'refresh', upstream.videos, 1, 'indeterminate')
    upstream.fault = 'loop'
    interrupted = discover('loop', 'complete', IDS[:100], 1, None)
    upstream.fault = None
    assert interrupted == discover('resumed', 'complete', IDS, 2, 'exhaustive')
    assert len([r for r in upstream.requests if 'browse' in r[1]]) == 3
    binding = dict(slot='youtube-data-api', id='opaque')
    key = dict(binding=binding, origin='https://' + API, address='127.0.0.44', header='x-goog-api-key')
    grant.write_text(encoded(dict(policy, complete_key=key)))
    before = len(upstream.requests)
    missing = discover('missing', 'complete', [], 0, None)
    assert len(upstream.requests) == before
    token = grant.with_name('youtube-data-api.token')
    token.touch(mode=0o600)
    token.write_text('synthetic-secret-discovery')
    upstream.fault = 'bad'
    interrupted = discover('malformed', 'complete', IDS[:50], 1, None)
    assert interrupted == missing
    upstream.fault = None
    assert interrupted == discover('api', 'complete', IDS, 3, 'exhaustive')
    assert sum('/channels?' in path for _, path in upstream.requests) == 1
    discover('unchanged', 'complete', IDS, 3, 'exhaustive')
    upstream.videos = [SECOND]
    discover('rollover', 'refresh', [SECOND], 1, 'indeterminate')
    upstream.fault = 'private'
    discover('gap', 'complete', [v for v in IDS if v != SECOND], 3, 'partial')
    assert len(known) == len(set(known.values())) == len(IDS)
    token.unlink()
    grant.write_text(encoded(policy))
    # An artifact-only revision change must not manufacture a second catalogue.
    candidate = ROOT / 'candidate'
    shutil.copytree(PACKAGE, candidate)
    (candidate / 'history.py').open('a').write('\n# candidate\n')
    revision = reply(env, 'plugin:install', str(candidate))['revision']
    args = ('input:create-external', 'youtube', revision, 'input', BASE+'/channel/'+CHANNEL,
            '--replace-input', source, '--producer-namespace')
    assert command(str(BIN), *args, 'another-domain', env=env, check=False).returncode != 0
    assert reply(env, *args, DOMAIN)['id'] == source
    shutil.copytree(grant.parent, grant.parents[2] / revision / 'input')
    upstream.grid = False
    discover('replacement', 'complete', IDS, 2, 'exhaustive')
    assert not vault.journal.exists()


def main():
    assert __debug__
    ROOT.mkdir(mode=0o700)
    deployment = configure_cgroup()
    group_limits(deployment, 32, 512 << 20, 100000)
    group = deployment / digest('youtube')
    group.mkdir()
    group_limits(group, 20, 512 << 20, 80000)
    upstream = Listing()
    with upstream.serve(ROOT) as original, database() as (url, sql):
        policy = {k: original[k] for k in ('origin', 'address', 'ca_pem')}
        vault, source, grant = install(url, deployment, policy)
        exercise(vault, source, grant, upstream, policy)
        save('requests', upstream.requests)
        for file in ROOT.rglob('*'):
            if file.is_file():
                assert b'synthetic-secret-' not in file.read_bytes(), file


if __name__ == '__main__':
    main()
