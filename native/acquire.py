"""Pinned yt-dlp adapter. No network namespace access or output filesystem."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import struct
import sys
from urllib.parse import parse_qs, urlsplit

TOOL = Path('/usr/bin/yt-dlp')
PIN = '64dc23fcd1838b1c085d20b4e60c63add7d8847f93348f58f28dc91ddf9a07cf'
if hashlib.sha256(TOOL.read_bytes()).hexdigest() != PIN:
    raise RuntimeError('Unapproved yt-dlp archive')
sys.path.insert(0, str(TOOL))
from yt_dlp import YoutubeDL
from yt_dlp.extractor.youtube.jsc._builtin.ejs import ScriptSource
from yt_dlp.networking.common import RequestHandler, Response
from yt_dlp.networking.exceptions import HTTPError, TransportError
from yt_dlp.utils import DownloadError

DENO = '/plugin/deno'


# Prefer separate originals to a remux. No FFmpeg, temporary media, DASH
# manifests or unbounded playlists in this profile. yt-dlp selects the tracks.
FORMAT = ('bestvideo[protocol=https][ext=mp4][vcodec^=avc1][height<=720][filesize>0]+'
          'bestaudio[protocol=https][ext=m4a][acodec^=mp4a][filesize>0]/'
          'best[protocol=https][ext=mp4][vcodec^=avc1][acodec^=mp4a][height<=1080][filesize>0]')


class Body(io.RawIOBase):
    def __init__(self, length, check_signature):
        self.remaining = length
        self.check = check_signature

    def read(self, size=None):
        count = self.remaining if size is None or size < 0 else min(size, self.remaining)
        data = wire.read(count)
        if len(data) != count:
            raise TransportError('Truncated response')
        self.remaining -= count
        if self.check and count:
            if data[4:8] != b'ftyp':
                raise TransportError('Unexpected media signature')
            self.check = False
        return data


class CoreRH(RequestHandler):
    _SUPPORTED_URL_SCHEMES = ('https',)
    _SUPPORTED_PROXY_SCHEMES = ()
    _SUPPORTED_FEATURES = ()
    error = None
    media = None
    session = False

    def _check_extensions(self, extensions):
        super()._check_extensions(extensions)
        for key in ('cookiejar', 'timeout', 'legacy_ssl', 'keep_header_casing'):
            extensions.pop(key, None)

    def _send(self, request):
        if self.session and CoreRH.error:
            raise TransportError('Playback session stopped')
        url = urlsplit(request.url)
        headers = self._get_headers(request)
        if self.media:
            if request.url != self.media['url'] or request.method != 'GET':
                raise TransportError('Unexpected download target')
            fields = [(k, v) for k, v in headers.items() if k.lower() == 'range']
        else:
            if url.netloc != 'www.youtube.com':
                raise TransportError('Unexpected extraction target')
            fields = [(k, v) for k, v in headers.items() if k.lower() in {
                'accept', 'accept-language', 'user-agent', 'content-type', 'origin',
                'referer', 'x-youtube-client-name', 'x-youtube-client-version', 'x-goog-visitor-id'}]
            if self.session:
                cookie = self._get_cookiejar(request).get_cookie_header(request.url)
                if not cookie:
                    raise TransportError('Playback session unavailable')
                fields.append(('cookie', cookie))
                fields.extend((k, str(v)) for k, v in headers.items() if k.lower() in {
                    'authorization', 'x-origin', 'x-goog-authuser', 'x-goog-pageid',
                    'x-youtube-bootstrap-logged-in'})
            fields.append(('accept-encoding', 'identity'))
        body = request.data or b''
        frame = json.dumps(dict(method=request.method, url=request.url, headers=fields,
                                length=len(body))).encode()
        wire.write(struct.pack('!I', len(frame)) + frame + body)
        wire.flush()
        size, = struct.unpack('!I', wire.read(4))
        if size > 1024 * 1024:
            raise TransportError('Header limit')
        reply = json.loads(wire.read(size))
        if 'error' in reply:
            CoreRH.error = reply['error']
            raise TransportError('Core HTTP request failed')
        status = reply['status']
        headers = dict(reply['headers'])
        if self.session and status in (401, 403):
            CoreRH.error = 'authentication'
        if status not in (200, 206):
            # yt-dlp can continue after a failed optional request without
            # consuming the error body. Keep the next broker frame aligned.
            body = Body(reply['length'], False)
            while body.remaining:
                body.read(65536)
            raise HTTPError(Response(io.BytesIO(), request.url, headers, status=status))
        first = False
        if self.media:
            if headers.get('content-type', '').split(';')[0] != self.media['mime']:
                raise TransportError('Unexpected media type')
            offset = self.media['offset']
            end = offset + reply['length']
            size = self.media['bytes']
            if status == 206:
                if headers.get('content-range') != f'bytes {offset}-{end - 1}/{size}':
                    raise TransportError('Invalid media range')
            elif offset or end != size:
                raise TransportError('Unexpected media length')
            if end > size or end == offset:
                raise TransportError('Invalid byte count')
            first = offset == 0
            self.media['offset'] = end
        return Response(Body(reply['length'], first), request.url, headers, status=status)


class MediatedDL(YoutubeDL):
    def build_request_director(self, handlers, preferences=None):
        return super().build_request_director([CoreRH])


def track(record, name):
    url = urlsplit(record['url'])
    stamp = parse_qs(url.query).get('lmt', [])
    if (not re.fullmatch(r'[a-z0-9-]+\.googlevideo\.com', url.netloc) or url.path != '/videoplayback'
            or url.scheme != 'https' or len(stamp) != 1 or not stamp[0].isdecimal()
            or record.get('has_drm') or record.get('is_drc') or not record['format_id'].isdigit()):
        raise ValueError('Unsupported representation')
    return dict(name=name, format=record['format_id'], height=record.get('height'),
                bytes=record['filesize'], modified=stamp[0], url=record['url'],
                mime='audio/mp4' if name == 'audio' else 'video/mp4')


def extract(ydl, request):
    info = ydl.extract_info('https://www.youtube.com/watch?v=' + request['id'], download=False)
    if (info['id'] != request['id'] or info['channel_id'] != request['channel']
            or info.get('live_status') not in ('not_live', None) or info.get('is_live')):
        raise ValueError('Unsupported video')
    if info.get('requested_formats'):
        video, audio = info['requested_formats']
        tracks = [track(video, 'video'), track(audio, 'audio')]
    else:
        tracks = [track(info, 'media')]
    return dict(id=info['id'], channel=info['channel_id'], title=info['title'],
                description=info.get('description') or '', duration=info.get('duration'), tracks=tracks)


def playback_session(ydl):
    # Require a dedicated, YouTube-only jar. Never merge browser state, save
    # updates to disk or silently fall back to an anonymous extraction.
    try:
        jar = list(ydl.cookiejar)
        return (all(c.domain in ('.youtube.com', 'youtube.com', 'www.youtube.com') for c in jar)
                and ydl.get_info_extractor('Youtube').is_authenticated)
    except Exception:
        return False


def check_runtime(ydl):
    # This pinned yt-dlp can report a supported version even when the runtime
    # cannot initialise V8. Execute its own verified EJS bundle before HTTP.
    ie = ydl.get_info_extractor('Youtube')
    ie.initialize()
    provider = ie._jsc_director.providers['Deno']
    runtime = provider.runtime_info
    if not runtime or runtime.path != DENO or runtime.version != '2.9.7':
        raise RuntimeError('Packaged Deno unavailable')
    scripts = (provider._lib_script, provider._core_script)
    if any(s.source != ScriptSource.PYPACKAGE or s.version != '0.9.0' for s in scripts):
        raise RuntimeError('Expected bundled EJS scripts')
    # Empty workload, no player fetch. Exercises the same Deno runner as extraction.
    result = provider._run_js_runtime(provider._construct_stdin('({})', True, []))
    if json.loads(result) != {'type': 'result', 'responses': []}:
        raise RuntimeError('EJS execution failed')
    return dict(deno=runtime.version, path=runtime.path, ejs=scripts[0].version,
                scripts={s.type.value: s.hash for s in scripts})


def main():
    cookies = os.environ.pop('STASHD_CREDENTIAL_YOUTUBE_COOKIES', None)
    os.environ.update(DENO_NO_UPDATE_CHECK='1', DENO_DIR='/tmp/deno', DENO_NO_PACKAGE_JSON='1')
    request = {} if sys.argv[1] == 'check-runtime' else json.load(sys.stdin)
    opts = dict(quiet=True, no_warnings=True, noprogress=True, cachedir=False, noplaylist=True,
                retries=0, extractor_retries=0, continuedl=False, nopart=True, updatetime=False,
                format=FORMAT, check_formats=False, outtmpl='-', logtostderr=True,
                js_runtimes={} if sys.argv[1] == 'download' else {'deno': {'path': DENO}},
                remote_components=[], extractor_args={'youtube-ejs': {'jitless': ['true']}})
    if sys.argv[1] == 'extract' and not re.fullmatch(r'[a-zA-Z0-9_-]{11}', request['id']):
        raise ValueError('Invalid video identity')
    if cookies is not None:
        if sys.argv[1] != 'extract' or request.get('session') is not True:
            raise ValueError('Unexpected credential')
        opts['cookiefile'] = io.StringIO(cookies)
        CoreRH.session = True
    with MediatedDL(opts) as ydl:
        if sys.argv[1] == 'check-runtime':
            print(json.dumps(check_runtime(ydl)))
        elif sys.argv[1] == 'extract':
            if request['session'] and (not CoreRH.session or not playback_session(ydl)):
                print(json.dumps({'error': 'authentication'}))
                return
            check_runtime(ydl)
            try:
                result = extract(ydl, request)
                if CoreRH.session and CoreRH.error:
                    result = {'error': CoreRH.error}
            except DownloadError as error:
                if CoreRH.error:
                    result = {'error': CoreRH.error}
                elif 'sign in' in str(error).lower():
                    result = {'error': 'authentication'}
                else:
                    raise
            print(json.dumps(result))
        elif sys.argv[1] == 'download':
            CoreRH.media = dict(request, offset=0)
            ydl.params['http_chunk_size'] = 10 << 20
            ok, written = ydl.dl('-', dict(url=request['url'], protocol='https',
                                          filesize=request['bytes'], format_id=request['format'],
                                          ext='m4a' if request['name'] == 'audio' else 'mp4'))
            if not ok or not written or CoreRH.media['offset'] != request['bytes']:
                raise ValueError('Incomplete media download')
        else:
            raise ValueError('Unsupported action')


if __name__ == '__main__':
    # Never expose tool messages, signed URLs, or request data in helper events.
    if sys.argv[1:] == ['check-runtime']:
        main()
    else:
        with socket.socket(fileno=int(os.environ.pop('STASHD_HTTP_FD'))) as endpoint, endpoint.makefile('rwb') as wire:
            endpoint.set_inheritable(False)
            os.dup2(os.open(os.devnull, os.O_WRONLY), 2)
            main()
