# Stashd YouTube plugin

The root Composer project and `stashd-plugin/` target the [maintained PHP host](https://github.com/Lost-and-Fonds/stashd-core-php).
The separate [native channel Input and fixture proof](native/README.md) target
Rust Core's v0.20 profile. They do not use the PHP host's manifest or SDK.
The features and distribution instructions below describe the PHP-host plugin only.

For native development, see the [PHP/native behavioural reconciliation](native/RECONCILIATION.md).
It records the accepted direction, which existing capabilities to reuse, deliberate
behavioural differences, and the staged implementation priorities. The native README
describes the implementation and its evidence, not full PHP parity.

`stashd/youtube` provides a YouTube Input for Stashd. It accepts channel,
handle, playlist, video, Shorts, mobile, and YouTube Music URLs, discovers
items from Atom feeds during routine refreshes, and uses the YouTube Data API
for complete enumeration when a `youtube-data-api` credential is granted, with
yt-dlp enumeration as the alternative.

Acquisition runs through the declared `yt-dlp` helper and preserves primary
media, `.info.json` metadata, thumbnails, and optional VTT captions. Video
acquisition currently selects the best available video and audio using yt-dlp,
without an explicit height cap; audio mode extracts MP3 at 128 kbps. Shorts and
live/premiere exclusions default to enabled where discovery can classify them;
see the reconciliation for the current heuristic limitations.

Optional authenticated-download credentials are configured under Stashd's
plugin credentials: upload a Netscape-format `cookies.txt` file and, when
needed, enter a PO token. A bare token is sent as a `web.gvs` token; an explicit
context can be supplied as `web.gvs+TOKEN`. Credentials are encrypted by
Stashd, passed only to this plugin during acquisition, and the temporary cookie
file is removed before acquired files are staged.

Production installation uses Stashd's OCI installer (`stashd:plugin-install
ghcr.io/lost-and-fonds/youtube:<version>`). Composer is for local development
only. The package includes Deno for yt-dlp's YouTube challenge solving, plus
`yt-dlp` and FFmpeg. Run `composer test` for
offline fixture tests. Stashd remains authoritative for identity, Vault state,
and promotion; this package owns YouTube protocol behavior only.

## Release artifact

`stashd-plugin/helpers.lock.json` pins Deno, yt-dlp, and FFmpeg payloads for
linux/amd64 and linux/arm64. Core verifies and materializes them; host PATH is
not used.
