# YouTube channel Input for native RPC v1

This is a **bounded public-channel port** for `stashd:plugin@0.20.0`, not a release of the Composer plugin. The Rust guest uses `stashd-sdk` and the released `stashd-protocol` 0.1.0. PHP 8.5 parses the provider documents inside the guest sandbox. No PHP SDK, Core implementation or local repository is part of the installed package.

## Behaviour and live gate

- Select `https://www.youtube.com/channel/UC…` with the canonical channel ID, component `input` and producer namespace `youtube.com/channel-uploads-v1`. The probe and resolution are local. Discovery commits one bounded Atom window; **indeterminate** coverage is intentional. Neither Complete nor Refresh proves the feed contains the whole channel. No enumeration beyond that window, handle resolution, filtering, captions, artwork, authentication, live streams or segmented/adaptive formats are promised.
- The Input checks the Atom and watch-page channel/video identities. It takes direct progressive AVC/AAC MP4 candidates with explicit length and modification stamp from `ytInitialPlayerResponse`. The host-approved `/usr/bin/yt-dlp` selects the best such format up to 1080p via `--load-info-json - --simulate --no-check-formats`. It reads real format records from a temporary staged stream. It **does not download**, solve player challenges or get a network namespace with connectivity. The guest checks the executable's SHA-256 against `SELECTOR` before requesting it; that is a version check, not protection against a privileged host changing the file during launch.
- All requests use Core HTTP. Only Core connects. The primary pinned HTTPS grant serves Atom, watch and oEmbed. For the selected `https://<subdomain>.googlevideo.com/videoplayback?...` the operator must separately grant that **exact** CDN HTTPS origin and address under `downloads` for this revision/component. See Core `docs/storage.md` for policy and budgets. No plugin networking, wildcard, ambient proxy, redirect following or credentials. Core spools the response under its allocation and returns a byte stream; the guest checks HTTP status, media type and MP4 signature and writes bounded chunks under the exact reservation before checkpointing. This is not a full decoder or assurance that any particular live channel exposes this representation.
- The two semantic Assets are `media` and `metadata`. Canonical video reference, channel, format, size, modification stamp and selector pin accompany both receipts. The JSON Asset includes the discovery observation, player title and description, and oEmbed author. Do not archive expiring playback URLs. After interruption the guest re-reads the player and reselects, compares its representation and metadata basis, pages outstanding state, confirms compatibility and skips accepted components. It cannot mix a changed basis into the saved capture. Core owns custody, settlement, publication and release.
- A **supervised feasibility trial** can test this route only after the operator selects a suitable channel, prepares Morrie independently (including storage qualification, capacity, helper and exact grants), and authorises live access. CDN hosts and IPs may change. If a matching signed direct format or a permitted origin is unavailable, stop or review a new exact grant; do not broaden sandbox access. Neither live availability nor whole-channel completeness follows from this proof.

## Recorded fixture result

On 27 December 2026 the local run `run9` passed with provider `5b790365e0dbf618e0c73b6317ef1e9130390089` and the Core and SDK commits below. Core installed package revision `83e8c512907c174e8ae00f88067cea1d3f58fe7b1488c8588c94c7fbc0ca9fbe`. This identifies those package bytes, not a release tag or a promise that another toolchain will produce an identical binary.

The verifier checked two Items and four Assets, including historical exports after a title correction. After worker death, two Attempts shared one media download and the same custody receipt. Cancellation drained the guest and helper processes. A missing grant, mismatched video identity, disguised HTML and short media each failed without publication. All upstream responses came from loopback, not YouTube.

## Build the development package

The fixture used [SDK source `1832051`](https://github.com/Lost-and-Fonds/stashd-rust-sdk/commit/18320514b994c2d86eddb262f4454db8379a1ced) via a local Cargo patch. The current manifest pins that **same source** directly from Git, not a crates.io SDK release. No sibling repository is required to build. From `native/`, with Rust, Cargo, `jq` and GNU coreutils, choose an existing private `WORK` directory and a new output path:

```sh
cargo fetch --locked
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
./package.sh "$WORK/package"
```

After fetching, use `CARGO_NET_OFFLINE=true` to build from cache. The script records the resolved SDK commit in `sdk.commit`. It stages only the native executable, manifest, two PHP files and that provenance record.

## Reproduce the controlled channel run

For the integration test only, set `CORE` to an absolute checkout of Core `0f4467588027d38acec80023db3a3f2c9eb2c0f7` (after PR #28). Use the package built above and a private disposable directory on supported local storage. Requirements: Linux, user-systemd delegated cgroups, Bubblewrap ≥0.10, `psql`, Podman with `docker.io/library/postgres:19.0-alpine` already present, Python 3, OpenSSL, `/usr/bin/php` 8.5 with DOM and libxml ≥2.13 under `-n`, and yt-dlp 2026.12.12 SHA-256 `64dc23fcd1838b1c085d20b4e60c63add7d8847f93348f58f28dc91ddf9a07cf`. The fixture binds **only** `127.0.0.42:443` and `127.0.0.43:443`; both need to be available to the unprivileged test account. It generates a private TLS certificate per run; no system trust or DNS changes. Do not run as root or change host settings for the test.

```sh
(cd "$CORE" && cargo build --locked --features custody-fault-injection)
/usr/bin/php -n parser_test.php
systemd-run --user --unit "stashd-capacity-channel-$RANDOM" --wait --pipe --collect \
  --property=Delegate=yes --property=DelegateSubgroup=supervisor --working-directory="$PWD" \
  /usr/bin/python3 -B tests/channel.py "$CORE" "$WORK/package" "$WORK/proof"
```

`tests/channel.py` uses explicit Core test infrastructure for a disposable PostgreSQL 19.0 database, kernel cgroup limits and a process-crash proof authority. It runs `plugin:install`, independently computes the revision, then drives `input:create-external`, `input:discover`, `input:acquire` and `operations:work`. Only the upstream HTTP responses are fixtures. The two tiny MP4s are synthetic red and blue half-second frames with silent audio, generated with FFmpeg's `color` and `anullsrc` sources, `libx264` and AAC. They contain no downloaded material.

The database is removed on exit. Keep the new proof directory private: it contains a disposable plugin store, grants, proof Vault, independent `asset:export` copies and witnesses. `install.json` records the exact artifact identity. `initial`, `repeat`, `edited` JSON record receipts and pins. Fresh v0.20 captures have distinct transactions and v1/v2/v3 pins even when the content is unchanged; unchanged file digests reuse physical OCFL payloads. Reconciliation of the same transaction is idempotent. The harness verifies both historical versions and corrected metadata, and computes the source and producer bindings independently.

`cancel.json` observes guest and helper descendants at the Core helper-start fault barrier, then normal Operations cancellation and cgroup drain. `denied.json` withholds the CDN grant, `wrong-video.json` changes the player identity, `not-media.json` returns HTML with the expected MIME type and length, and `short.json` serves one byte less than the player declared. All four must fail without an acceptance, settlement, result or inventory change. Failed Assignments are explicitly cancelled **after** the failed state is recorded to permit the next Run. For `recovery.json` the harness kills the actual worker when the post-checkpoint oEmbed request arrives. It asks the custody authority to collect abandoned staging allocations, verifies that accepted bytes and receipt survive, waits out both real leases, then checks the original media receipt, single media request, replacement Attempt and v4 export. `requests.json` records loopback activity. This is a process-death proof only; not an abrupt restart, live archive, deployment qualification or throughput test.

## Distribution boundary

Use the existing [Stashd packer](https://github.com/Lost-and-Fonds/stashd-packaging/tree/9976c13a4b1a101a97792b927c32a509a6a3f4bc) on the staged directory, not the repository or the PHP OCI builder. For a matching Linux amd64 build, `stashd-pack "$WORK/package" linux-amd64 "$WORK/layout"` creates a **local** OCI layout. Use the packer's pinned umoci 0.6.0 and ORAS 1.3.3. The OCI manifest digest identifies the transport artifact; Core's package revision identifies the unpacked tree. They are not interchangeable. Core currently installs a directory, not an OCI reference.

Before native distribution, verify the released SDK dependency, platform binaries and host requirements (including PHP extensions under `-n` and the approved selector), preserve licences and build inputs, and verify the unpacked package against the intended host. Keep revision-specific operator grants outside the image. The existing `v*` publishing workflow targets the PHP package; do not use it to tag a native build.
