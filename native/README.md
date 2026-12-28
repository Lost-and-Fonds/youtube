# YouTube channel Input for native RPC v1

Experimental `stashd:plugin@0.20.0` Linux amd64 Input. See [the PHP/native reconciliation](RECONCILIATION.md) for the maintained reference, priorities and deliberate differences. This is not the Composer plugin or a release.

## Channel discovery (no acquisition)

Select `https://www.youtube.com/channel/UC…`, component `input`, producer namespace `youtube.com/channel-uploads-v1`. Probe and resolution are local. To move an existing compatible Input, add `--replace-input INPUT_ID` to `input:create-external` with the reviewed new revision; do not create an unrelated catalogue. Keep prior packages for existing Runs.

* `input:discover INPUT_ID --intent refresh` is one cheap, **indeterminate** Atom window. The feed root alone may omit `UC`; entries match the full ID. A missing entry is not deletion.
* Use `input:discover INPUT_ID --intent complete` initially and periodically to reconcile history. Run Operations and inspect `input:discovery RUN_ID` and `input:discoveries RUN_ID [AFTER]`; discovery alone does not admit acquisition. Schedule the two intents independently, not a third discovery mode.
* Without an API binding, the guest makes only anonymous, Core-mediated uploads-playlist browse requests. `history.py` uses the pinned yt-dlp `YoutubeTabIE` client context, flat playlist iterator and continuation extractor **offline**, one page at a time. It never follows a video URL or requests media. Relative timestamps are not publication dates; `published` may be null. No helper HTTP grant, playback session, CDN pin or JS runtime is needed for discovery.
* With the optional `youtube-data-api` binding, complete calls `channels.list` for the uploads playlist then `playlistItems.list` in pages of at most 50. Use the primary exact `https://www.youtube.com` grant for refresh and this additional `http.json` field for complete (replace the example IP with a reviewed pin):

```json
"complete_key": {
  "origin": "https://www.googleapis.com", "address": "192.0.2.1",
  "header": "x-goog-api-key", "binding": {"slot": "youtube-data-api", "id": "catalogue"}
}
```

As the Core service account install a dedicated API-restricted key from a private file, **not** an argument containing its value: `install -m 600 /secure/key-file "$STASHD_PLUGIN_HTTP_GRANTS/$REVISION/input/youtube-data-api.token"`. Keep grants outside the package and runtime mounts. Core supplies only the opaque reference, injects the sensitive header on exact HTTPS GETs and rechecks the grant and key on each request. An unavailable or rejected key fails the invocation, not an anonymous retry. Remove the binding and token to disable it between Runs. Neither strategy authorises playback.

Each acknowledged batch stores stable video IDs, canonical watch references, observation facets and the next cursor together. Resume with the same intent, Input and strategy. Invalid listings, changed split pages, token cycles and interruption fail without claiming completion. A known unavailable entry or inconsistent API count makes coverage partial; exhaustive means the end of this accessible uploads listing, not a historical snapshot of deleted/private works or evidence of acquisition. The current profile bounds pages to 4 MiB, 512 continuations and Core's per-invocation budgets. Refresh remains separate.

## Current acquisition profile
* PHP 8.5 parses Atom only. `acquire.py` imports the SHA-256-pinned yt-dlp 2026.12.12 zipapp in isolated Python. `YoutubeDL.extract_info` extracts the selected video, verifies availability and chooses formats. The adapter checks the exact video and channel. `YoutubeDL.dl` runs yt-dlp's HTTPS downloader, including its byte-range requests, once per unaccepted track. There is no in-house player parser, URL extractor, fallback downloader, raw network access or postprocessing on the Vault.
* Policy: require exact sizes and modification stamps. Prefer original separate AVC MP4 up to 720p plus AAC M4A, otherwise a combined AVC/AAC MP4 up to 1080p. Unlike the PHP default this explicitly bounds quality. Preserve separate originals as `video` and `audio` components of one `media` Asset, or `media` for a combined file. No lossy conversion or remux; FFmpeg is used only for test media. This profile does not support live, DRM, manifests or PO tokens. Extraction uses the packaged Deno 2.9.7 at `/plugin/deno` and the verified local yt-dlp-ejs 0.9.0 scripts in the pinned zipapp. No runtime component fetching. A sign-in refusal is terminal authentication failure. A Data API key does not grant playback rights.
* The helper has no routable network namespace. Its only yt-dlp request handler exchanges frames over Core's private `STASHD_HTTP_FD`. Core checks exact HTTPS origins, IP pins, cooldown, grant validity and cumulative byte budget; guest and helper share that budget. Signed URLs travel only in transient helper records, never CLI arguments, checkpoints, diagnostics or archival metadata. yt-dlp media stdout goes directly to the reservation writer. The adapter checks MIME, ranges and MP4 signature. The SDK checks activity, normal zero exit, writer identity, finished size and checkpoint receipt. The host owns acceptance, verification, publication and release. Cancellation or a failed helper cannot turn a partial stream into a successful checkpoint.
* `urn:stashd:youtube:capture:2` records canonical source, channel, video, tool digest and track identities. The `metadata` Asset contains this provenance, discovery observation, yt-dlp title, description and duration, with oEmbed author after title verification. Resume re-extracts, compares the `youtube/2/` basis, checks state, confirms compatibility and skips accepted components. A v1 capture is not silently resumed under the new basis.

## Optional dedicated playback session

Default extraction is anonymous. For an operator-authorised dedicated account,
use a Core with `helper_credential` support. In addition to the grants below,
set this `http.json` member for the **reviewed installed revision** only:

```json
"helper_credential": {
  "slot": "youtube-cookies", "id": "dedicated-playback",
  "program": "python3", "args": ["-ISB", "/plugin/acquire.py", "extract"],
  "environment": "STASHD_CREDENTIAL_YOUTUBE_COOKIES"
}
```

The `id` is an opaque selector, never the credential. Provision only a dedicated
YouTube-only Netscape file as `youtube-cookies.helper` beside the private
policy (service owner, 0600, ≤32 KiB; prefer temporary storage). Never use a
personal profile, another deployment's session, or a browser-wide cookie file.
This grants the reviewed extractor and its dependencies access to the session
for every Acquisition on that revision/component. Use an isolated grant root.
The helper loads the jar in memory, checks yt-dlp recognises authentication,
and sends session headers only to `https://www.youtube.com`. It does not save
updates. Discovery, oEmbed and downloads remain anonymous. An unavailable,
invalid or refused session fails the attempt, not a retry without credentials.
Remove the grant, cancel any in-flight work, remove the file and revoke the
session when done. A session does not guarantee availability of formats or
fresh CDN grants. Keep any provider account restrictions in mind.

## Build and install

Use Linux amd64, Rust 1.100.1, jq, GNU coreutils, unzip, `gh` (unless `STASHD_DENO_ARCHIVE` is an absolute path to the pre-fetched locked ZIP) and the SDK Git revision in `Cargo.lock` (the writer API is not in crates.io 0.1.0). From `native/`, set `WORK` to an absolute new private directory outside the repository:

```sh
set -eu
mkdir -m 700 "$WORK"
cargo fetch --locked
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
/usr/bin/php -n parser_test.php
CARGO_NET_OFFLINE=true ./package.sh "$WORK/package" > "$WORK/package.sha256"
```

The nine package files are the native executable, manifest, Atom parser and entry point, acquisition and history Python adapters, `sdk.commit`, `deno` and `deno.LICENSE`. Only staging may fetch the Deno archive; its checksum comes from the PHP helper lock. No credentials or grants are bundled. For a local OCI round trip use [stashd-packaging `9976c13`](https://github.com/Lost-and-Fonds/stashd-packaging/tree/9976c13a4b1a101a97792b927c32a509a6a3f4bc), umoci 0.6.0 and ORAS 1.3.3 as in [CI](../.github/workflows/ci.yml). Verify third-party digests independently.

```sh
digest=$("$PACK" "$WORK/package" linux-amd64 "$WORK/layout")
oras cp --from-oci-layout --to-oci-layout "$WORK/layout@$digest" "$WORK/checked:stashd"
test "$(oras resolve --oci-layout "$WORK/checked:stashd")" = "$digest"
umoci unpack --rootless --image "$WORK/checked:stashd" "$WORK/bundle"
root="$WORK/bundle/rootfs"
(cd "$root" && sha256sum -c "$WORK/package.sha256")
diff -qr "$WORK/package" "$root"
test -x "$root/youtube-input"
test -x "$root/deno"
```

Use `plugin:install` on the unpacked directory. The Core revision is distinct from the OCI manifest digest. Review the exact package, tool provenance and runtime before granting `STASHD_PLUGIN_HELPERS=python3` (interpreter approval covers its arguments). Provide `/usr/bin/python3`, `/usr/bin/php` 8.5 with DOM and libxml ≥2.13 under `-n`, and `/usr/bin/yt-dlp` SHA-256 `64dc23fcd1838b1c085d20b4e60c63add7d8847f93348f58f28dc91ddf9a07cf`. Use a Core supporting the helper HTTP broker, sparse-memory filter profile and source selector. The exact revision/component grant must include `helper_http: ["python3"]`, `https://www.youtube.com` and its pinned IP, sufficient `maximum_transfer_bytes`, and individually reviewed `downloads` HTTPS origin/IP pairs for the selected CDN. See Core `docs/storage.md`. A returned URL is not authorisation. Never use wildcard grants, system proxy settings or inherited credentials. Missing access must stop acquisition, not trigger broader permissions.

V8 reserves a sparse virtual arena at startup. Set this additional member in the exact revision/component `http.json`, even for anonymous extraction:

```json
"sparse_memory_filter": {
  "program": "python3", "args": ["-ISB", "/plugin/acquire.py", "extract"]
}
```

This selects the bounded virtual-address profile for extraction only. Keep the finite cgroup memory and task limits. Do not approve Deno as a separate host helper. The adapter removes the credential and broker environment entries before running Deno and marks the socket non-inheritable. The pinned yt-dlp runner uses local EJS with `--no-remote`, `--no-npm`, `--cached-only`, no permission prompts and JIT disabled. Player data still uses Core HTTPS, not a runtime dependency download.

For an offline deployment probe, mount the installed package read-only at `/plugin` in the helper sandbox with the extraction resource profile. Run `/usr/bin/python3 -ISB /plugin/acquire.py check-runtime` with no session or broker. Require the expected Deno path/version, EJS version and both script hashes. It executes an empty workload through yt-dlp's Deno provider, as does every extraction before HTTP. A version probe alone does not test V8 startup. No live playback is implied.

Use `input:discover INPUT --intent refresh`, inspect `input:discoveries RUN`, then `input:acquire RUN --source-id SOURCE_ID`. Omitting the selector admits a bulk refill. Inspect actual Assignment and custody results, then independently verify exact pinned exports. Do not infer success from worker exit status or feed visibility.

The focused offline test runs the extraction entry point with a synthetic session and a rejecting socket pair. It checks the actual Deno launches, dependency flags, environment and broker close-on-exec flag. From `native/` with the unpacked `root` above:

```sh
prlimit --as=68719476736 --data=536870912 --cpu=60 --core=0 -- \
  bwrap --unshare-all --unshare-user --disable-userns --cap-drop ALL --clearenv \
  --ro-bind /usr /usr --ro-bind /bin /bin --ro-bind /lib /lib --ro-bind /lib64 /lib64 \
  --dev /dev --size 16777216 --tmpfs /tmp --ro-bind "$root" /plugin --chdir /plugin \
  --setenv HOME /tmp --setenv PATH /usr/bin:/bin -- /usr/bin/python3 -ISB - < tests/runtime.py
```

## Reproduce the controlled channel test

Use a disposable directory, a separate Core checkout (`CORE`), user-systemd delegation, Bubblewrap ≥0.10, psql, Podman with `docker.io/library/postgres:19.0-alpine` already present, FFmpeg, OpenSSL and the runtime above. The harness binds only `127.0.0.42:443` and `127.0.0.43:443`; both must already be available unprivileged. No system CA or DNS changes. Do not run as root.

```sh
(cd "$CORE" && cargo build --locked --features custody-fault-injection)
systemd-run --user --unit "stashd-capacity-channel-$RANDOM" --wait --pipe --collect \
  --property=Delegate=yes --property=DelegateSubgroup=supervisor --working-directory="$PWD" \
  /usr/bin/python3 -B tests/channel.py "$CORE" "$root" "$WORK/proof"
```

`tests/history.py` takes the same three arguments in a fresh delegated unit with a normal Core. It exercises a transient Atom 503 followed by successful retry of the same Demand (no history fallback), anonymous flat pages, synthetic API credentials, interruptions, rollover, overlap, package replacement and partial listings without admitting acquisition.

`tests/channel.py` uses the installed package, real yt-dlp, Core Operations, sandbox, cgroups, disposable PostgreSQL and a process-crash proof authority. Only provider HTTPS responses are fixtures. The half-second red and blue AVC/AAC clips are synthetic. Keep the result directory private. The harness checks two Items, historical exports, corrected metadata, exact pins and unchanged digest reuse. Fresh captures can create new versions without new payloads. It checks a synthetic playback session and replacement, primary-only authenticated requests, refusal, mid-extraction revocation, missing or mixed-domain files, wrong command and secret exclusion. It also checks helper cancellation, absent broker permission, denied CDN, sign-in, wrong identity, disguised HTML and truncation. Worker death at the post-checkpoint oEmbed request must retain the receipt without a repeated media request. Split-track tests verify three receipts, range responses, both original streams and unchanged reuse. These checks are not live preservation or a durability qualification.

The earlier `run9` package `83e8c512907c174e8ae00f88067cea1d3f58fe7b1488c8588c94c7fbc0ca9fbe` at provider `5b790365e0dbf618e0c73b6317ef1e9130390089` exercised the retired direct route. For the later successful live capture, exact pins, independent exports and unchanged-source repeat see the [accepted trial](RECONCILIATION.md#accepted-single-video-trial--28-december-2026-nzdt). Native distribution remains separate from PHP `v*` publishing.
