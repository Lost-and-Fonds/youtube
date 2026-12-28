"""Offline page adapter for the pinned yt-dlp flat uploads-playlist extractor."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acquire import YoutubeDL  # verifies the exact zipapp before importing yt-dlp
from yt_dlp.extractor.youtube import YoutubeTabIE
from yt_dlp.utils import traverse_obj


def listing(ie, data, channel, first):
    if data.get('error') or data.get('alerts'):
        raise ValueError('Listing unavailable or incomplete')
    if first:
        tabs = ie._extract_tab_renderers(data)
        tab, = [tab for tab in tabs if tab.get('selected')]
        section, = tab['content']['sectionListRenderer']['contents']
        renderer = section['itemSectionRenderer']
        if 'playlistVideoListRenderer' in renderer['contents'][0]:
            wrapper, = renderer['contents']
            renderer = wrapper['playlistVideoListRenderer']
            if renderer.get('playlistId') != 'UU' + channel[2:]:
                raise ValueError('Different playlist')
    else:
        items, = traverse_obj(data, (('onResponseReceivedActions', 'onResponseReceivedEndpoints'), ...,
                                     'appendContinuationItemsAction', 'continuationItems', {list}))
        renderer = {'contents': items}
    rows = renderer['contents']
    if not isinstance(rows, list) or not 1 <= len(rows) <= 101:
        raise ValueError('Unexpected playlist size')
    continuation = ie._extract_continuation(renderer)
    more = any(k in rows[-1] for k in ('continuationItemRenderer', 'continuationItemViewModel'))
    if more != bool(continuation) or renderer.get('continuations'):
        raise ValueError('Unsupported continuation')
    videos = rows[:-1] if more else rows
    if not 1 <= len(videos) <= 100:
        raise ValueError('Unexpected playlist page')
    entries = []
    gap = False
    # YouTube serves either traditional playlist rows or the newer lockup
    # grid, including on the uploads playlist. Require one result per row:
    # yt-dlp intentionally skips unknown renderers when used interactively.
    grid = 'lockupViewModel' in videos[0]
    extracted = ie._grid_entries({'items': videos}) if grid else ie._playlist_entries(renderer)
    for row, item in zip(videos, extracted, strict=True):
        if grid:
            video = row['lockupViewModel']
            if video['contentType'] != 'LOCKUP_CONTENT_TYPE_VIDEO':
                raise ValueError('Unexpected uploads row')
            video_id = video['contentId']
        else:
            video = row['playlistVideoRenderer']
            video_id = video['videoId']
        if video.get('isPlayable') is False or item['availability'] in ('private', 'subscriber_only', 'premium_only'):
            gap = True
            continue
        if item.get('channel_id') != channel or not item['title'] or item['id'] != video_id:
            raise ValueError('Invalid uploads entry')
        entries.append(dict(id=item['id'], title=item['title'], channel=channel, published=None))
    return dict(entries=entries, gap=gap, count=len(videos), next=continuation and continuation['continuation'])


if __name__ == '__main__':
    # No extractor dispatch, watch pages, URL resolution, JS runtime, network or media.
    with YoutubeDL({'quiet': True, 'extract_flat': True, 'skip_download': True, 'cachedir': False,
                    'js_runtimes': {}, 'remote_components': set()}, auto_init=False) as ydl:
        ie = YoutubeTabIE(ydl)
        if sys.argv[1] == 'context':
            print(json.dumps(ie._extract_context()))
        else:
            print(json.dumps(listing(ie, json.load(sys.stdin), sys.argv[2], sys.argv[1] == 'first')))
