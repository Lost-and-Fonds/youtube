"""Only substitute provider HTTPS responses. No external DNS, accounts or media."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import ssl
import subprocess
from threading import Event, Thread
from urllib.parse import urlsplit, parse_qs
from xml.sax.saxutils import escape

CHANNEL = 'UC' + '0123456789abcdefghijKL'
WEB = 'www.youtube.com'
CDN = 'rr1---sn-demo.googlevideo.com'
VIDEO = 'RedVideo001'
SECOND = 'BluVideo002'
PUBLISHED = '2026-01-02T03:04:05+00:00'
MEDIA = {video: Path(__file__).with_name(name + '.mp4').read_bytes()
         for video, name in [(VIDEO, 'red'), (SECOND, 'blue')]}


def entry(video, changed):
    title = 'Red & rose' if video == VIDEO else 'Blue'
    if changed and video == VIDEO:
        title += ' (corrected)'
    return dict(id=video, channel=CHANNEL, title=title, published=PUBLISHED)


class Upstream:
    def __init__(self):
        self.videos = list(MEDIA)
        self.changed = False
        self.fault = None
        self.requests = []
        self.ack = Event()
        self.release = Event()

    def feed(self):
        entries = ''.join(f'''<entry><yt:videoId>{v}</yt:videoId><yt:channelId>{CHANNEL}</yt:channelId>
            <title>{escape(entry(v, self.changed)['title'])}</title><published>{PUBLISHED}</published></entry>'''
                          for v in self.videos)
        return f'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
            <yt:channelId>{CHANNEL}</yt:channelId><title>Offline channel</title>{entries}</feed>'''.encode()

    def page(self, video):
        details = dict(videoId=video, channelId=CHANNEL, title=entry(video, self.changed)['title'],
                       shortDescription='Description for ' + video)
        if self.fault == 'wrong-video':
            details['videoId'] = SECOND
        formats = [dict(itag=itag, height=height, mimeType='video/mp4; codecs="avc1.42001E, mp4a.40.2"',
                        url=f'https://{CDN}/videoplayback?id={video}&itag={itag}&sig=not-archival',
                        contentLength=str(len(MEDIA[video])), lastModified='1730000000000000')
                   for itag, height in [(17, 144), (18, 360), (99, 2160)]]
        player = dict(playabilityStatus={'status': 'OK'}, videoDetails=details, streamingData={'formats': formats})
        return f'<html><script>var ytInitialPlayerResponse = {json.dumps(player)};</script></html>'.encode()

    def get(self, host, path):
        url = urlsplit(path)
        query = parse_qs(url.query)
        if host == WEB and path == '/feeds/videos.xml?channel_id=' + CHANNEL:
            return 200, 'application/atom+xml', self.feed()
        if host == WEB and url.path == '/watch' and query.get('v', [''])[0] in self.videos:
            return 200, 'text/html', self.page(query['v'][0])
        if host == CDN and url.path == '/videoplayback' and query.get('itag') == ['18']:
            if query.get('sig') != ['not-archival']:
                return 403, 'text/plain', b'missing fixture signature'
            data = MEDIA[query['id'][0]]
            if self.fault == 'not-media':
                # The right status, declared size and MIME type are insufficient.
                data = b'<html>not a video</html>'.ljust(len(data))
            return 200, 'video/mp4', data[:-1] if self.fault == 'short' else data
        if host == WEB and url.path == '/oembed' and query.get('format') == ['json']:
            video = parse_qs(urlsplit(query['url'][0]).query)['v'][0]
            if self.fault == 'interrupt':
                self.ack.set()
                assert self.release.wait(20)
            return 200, 'application/json', json.dumps(dict(
                title=entry(video, self.changed)['title'], author_name='Fixture author')).encode()
        return 404, 'text/plain', b'unexpected request'

    @contextmanager
    def serve(self, root):
        cert, key = root / 'fixture.pem', root / 'server.key'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', '/CN=' + WEB, '-addext', f'subjectAltName=DNS:{WEB},DNS:{CDN}',
                        '-addext', 'basicConstraints=critical,CA:FALSE', '-addext', 'extendedKeyUsage=serverAuth',
                        '-keyout', key, '-out', cert], check=True, stderr=subprocess.PIPE)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        key.unlink()
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                host = self.headers['Host']
                assert host == self.server.expected_host
                assert not self.headers.get('Authorization') and not self.headers.get('Cookie')
                fixture.requests.append([host, self.path.split('&sig=')[0]])
                status, mime, body = fixture.get(host, self.path)
                try:
                    self.send_response(status)
                    self.send_header('Content-Type', mime)
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError, ssl.SSLEOFError):
                    pass  # The interrupted worker's transport disappears.

        with ThreadingHTTPServer(('127.0.0.42', 443), Handler) as web, \
                ThreadingHTTPServer(('127.0.0.43', 443), Handler) as cdn:
            for server, name in [(web, WEB), (cdn, CDN)]:
                server.expected_host = name
                server.socket = tls.wrap_socket(server.socket, server_side=True)
                Thread(target=server.serve_forever, daemon=True).start()
            try:
                yield dict(origin='https://' + WEB, address='127.0.0.42', ca_pem=cert.read_text(),
                           downloads={'https://' + CDN: '127.0.0.43'}, maximum_transfer_bytes=16 << 20)
            finally:
                self.release.set()
                web.shutdown()
                cdn.shutdown()
